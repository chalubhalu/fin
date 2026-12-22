import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, FileText, Loader2, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  CashflowActualsSuggestionResponseSchema,
  CashflowModelResponseSchema,
  CashflowRecurringResponseSchema,
  YtdModelSuggestionsResponseSchema,
  type CashflowFixedExpense,
  type CashflowIncomeStream,
  type CashflowInvestmentAllocation,
  type CashflowSporadicBucket,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { formatMinorToInputString, parseAmountToMinor } from '../../lib/money';
import { generateClientId } from '../../lib/id';
import { useUiStore } from '../../stores/ui-store';
import { CashflowWaterfallStrip } from './CashflowWaterfallStrip';
import { InvestmentAllocationsCard, type AllocationRow } from './InvestmentAllocationsCard';
import { YtdModelSuggestionsPanel } from './YtdModelSuggestionsPanel';
import { IncomeReconciliationBanner } from '../../components/ui/IncomeReconciliationBanner';

interface IncomeRow {
  id: string;
  name: string;
  cadence: 'monthly' | 'biweekly' | 'semi_monthly' | 'annual';
  amountStr: string;
  taxPctStr: string;
  is_pretax: boolean;
  source_document_id: string | null;
  source_document_title: string | null;
  is_overridden: boolean;
}

interface FixedRow {
  id: string;
  name: string;
  category: string;
  amountStr: string;
}

interface SporadicRow {
  id: string;
  name: string;
  annualStr: string;
}

function minorToStr(minor: number): string {
  return minor ? formatCurrencyInputDisplay(formatMinorToInputString(minor)) : '';
}

function strToMinor(val: string): number {
  return parseAmountToMinor(val.trim() === '' ? '0' : val, 'USD') ?? 0;
}

function parseTaxBps(taxPctStr: string): number {
  const pct = Number(taxPctStr || 0);
  if (!Number.isFinite(pct)) return 0;
  return Math.max(0, Math.min(6000, Math.round(pct * 100)));
}

function formatTaxPctStr(effectiveTaxBps: number | null | undefined): string {
  if (effectiveTaxBps == null || !Number.isFinite(effectiveTaxBps)) return '0.0';
  return (Math.max(0, Math.min(6000, effectiveTaxBps)) / 100).toFixed(1);
}

function computeMonthlyEquivalent(amountMinor: number, cadence: IncomeRow['cadence']): number {
  if (cadence === 'biweekly') return Math.round((amountMinor * 26) / 12);
  if (cadence === 'semi_monthly') return amountMinor * 2;
  if (cadence === 'annual') return Math.round(amountMinor / 12);
  return amountMinor;
}

export function hydrateIncomeAmountMinor(s: CashflowIncomeStream): number {
  const eq = computeMonthlyEquivalent(s.amount_minor, s.cadence);
  if (s.gross_monthly_minor != null && s.gross_monthly_minor > eq * 1.02) {
    if (s.cadence === 'annual') return s.gross_monthly_minor * 12;
    if (s.cadence === 'biweekly') return Math.round((s.gross_monthly_minor * 12) / 26);
    if (s.cadence === 'semi_monthly') return Math.round(s.gross_monthly_minor / 2);
    return s.gross_monthly_minor;
  }
  return s.amount_minor;
}

export function CashflowModeler({
  scope,
  onNavigate,
}: {
  scope: ViewScope;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const queryClient = useQueryClient();
  const [incomes, setIncomes] = useState<IncomeRow[]>([]);
  const [fixedRows, setFixedRows] = useState<FixedRow[]>([]);
  const [everydayLow, setEverydayLow] = useState('');
  const [everydayTypical, setEverydayTypical] = useState('');
  const [everydayHigh, setEverydayHigh] = useState('');
  const [everydayScenario, setEverydayScenario] = useState<'low' | 'typical' | 'high'>('typical');
  const [sporadicRows, setSporadicRows] = useState<SporadicRow[]>([]);
  const [allocations, setAllocations] = useState<AllocationRow[]>([]);
  const [displayCadence, setDisplayCadence] = useState<'monthly' | 'quarterly' | 'annual'>('monthly');
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [highlightedSection, setHighlightedSection] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const cashflowFocusSection = useUiStore((s) => s.cashflowFocusSection);
  const setCashflowFocusSection = useUiStore((s) => s.setCashflowFocusSection);
  const setFocusDocumentId = useUiStore((s) => s.setFocusDocumentId);

  const openCitedDocument = (docId: string) => {
    setFocusDocumentId(docId);
    onNavigate?.('documents');
  };

  useEffect(() => {
    if (!cashflowFocusSection) return;
    setHighlightedSection(cashflowFocusSection);
    const el = document.getElementById(`cf-section-${cashflowFocusSection}`);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const firstInput = el.querySelector('input');
      if (firstInput instanceof HTMLInputElement) firstInput.focus();
    }
    setCashflowFocusSection(null);
    const timer = setTimeout(() => setHighlightedSection(null), 2200);
    return () => clearTimeout(timer);
  }, [cashflowFocusSection, setCashflowFocusSection]);

  const hydratedRef = useRef(false);
  const hydratedScopeRef = useRef<ViewScope | null>(null);
  const autoSaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const modelQuery = useQuery({
    queryKey: ['cashflow', 'model', scope],
    queryFn: () =>
      apiRequest(`/api/v1/cashflow/model?scope=${scope}`, { schema: CashflowModelResponseSchema }),
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const actualsQuery = useQuery({
    queryKey: ['cashflow', 'actuals-suggestion', scope],
    queryFn: () =>
      apiRequest(`/api/v1/cashflow/actuals-suggestion?scope=${scope}&months=6`, {
        schema: CashflowActualsSuggestionResponseSchema,
      }),
  });

  const recurringQuery = useQuery({
    queryKey: ['cashflow', 'recurring', scope],
    queryFn: () =>
      apiRequest(`/api/v1/cashflow/recurring?scope=${scope}`, {
        schema: CashflowRecurringResponseSchema,
      }),
  });

  const ytdQuery = useQuery({
    queryKey: ['cashflow', 'ytd-model-suggestions', scope],
    queryFn: () =>
      apiRequest(`/api/v1/cashflow/ytd-model-suggestions?scope=${scope}`, {
        schema: YtdModelSuggestionsResponseSchema,
      }),
  });

  useEffect(() => {
    const m = modelQuery.data;
    if (!m || hydratedScopeRef.current === scope) return;
    hydratedRef.current = false;
    hydratedScopeRef.current = scope;
    setIncomes(
      m.income_streams.map((s: CashflowIncomeStream) => ({
        id: s.id,
        name: s.name,
        cadence: s.cadence,
        amountStr: minorToStr(hydrateIncomeAmountMinor(s)),
        taxPctStr: formatTaxPctStr(s.effective_tax_bps),
        is_pretax: s.is_pretax,
        source_document_id: s.source_document_id ?? null,
        source_document_title: s.source_document_title ?? null,
        is_overridden: Boolean(s.is_overridden),
      })),
    );
    setFixedRows(
      m.fixed_expenses.map((f: CashflowFixedExpense) => ({
        id: f.id,
        name: f.name,
        category: f.category,
        amountStr: minorToStr(f.monthly_amount_minor),
      })),
    );
    setEverydayLow(minorToStr(m.everyday_expenses.low_minor));
    setEverydayTypical(minorToStr(m.everyday_expenses.typical_minor));
    setEverydayHigh(minorToStr(m.everyday_expenses.high_minor));
    setSporadicRows(
      m.sporadic_buckets.map((b: CashflowSporadicBucket) => ({
        id: b.id,
        name: b.name,
        annualStr: minorToStr(b.annual_amount_minor),
      })),
    );
    setAllocations(
      (m.investment_allocations ?? []).map((a: CashflowInvestmentAllocation) => ({
        id: a.id,
        label: a.label,
        target_account_id: a.target_account_id ?? '',
        monthlyStr: minorToStr(a.monthly_amount_minor),
        source: a.source,
        source_document_id: a.source_document_id ?? null,
        source_document_title: a.source_document_title ?? null,
        is_overridden: Boolean(a.is_overridden),
      })),
    );
    // Allow subsequent user edits to trigger 700ms debounced auto-save
    const t = setTimeout(() => {
      hydratedRef.current = true;
    }, 50);
    return () => clearTimeout(t);
  }, [modelQuery.data, scope]);

  const saveModel = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/cashflow/model', {
        method: 'PUT',
        body,
        schema: CashflowModelResponseSchema,
      }),
    onSuccess: (updatedData) => {
      setError(null);
      setSaveState('saved');
      queryClient.setQueryData(['cashflow', 'model', scope], updatedData);
      void queryClient.invalidateQueries({ queryKey: ['cashflow', 'summary'] });
      void queryClient.invalidateQueries({ queryKey: ['projections'] });
      void queryClient.invalidateQueries({ queryKey: ['pending-actions'] });
      void queryClient.invalidateQueries({ queryKey: ['forecast'] });
      void queryClient.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (err) => {
      setSaveState('error');
      setError(err instanceof ApiError ? err.message : 'Failed to auto-save cashflow model.');
    },
  });

  // Live waterfall calculations
  const monthlyGrossMinor = incomes.reduce(
    (sum, r) => sum + computeMonthlyEquivalent(strToMinor(r.amountStr), r.cadence),
    0,
  );
  const monthlyTaxMinor = incomes.reduce((sum, r) => {
    const gross = computeMonthlyEquivalent(strToMinor(r.amountStr), r.cadence);
    const bps = parseTaxBps(r.taxPctStr);
    return sum + Math.round((gross * bps) / 10000);
  }, 0);
  const monthlyNetMinor = monthlyGrossMinor - monthlyTaxMinor;
  const monthlyFixedMinor = fixedRows.reduce((sum, r) => sum + strToMinor(r.amountStr), 0);
  const lowMinor = strToMinor(everydayLow);
  const typicalMinor = strToMinor(everydayTypical);
  const highMinor = strToMinor(everydayHigh);
  const selectedEverydayMinor =
    everydayScenario === 'low' ? lowMinor : everydayScenario === 'high' ? highMinor : typicalMinor;
  const monthlySporadicMinor = sporadicRows.reduce(
    (sum, r) => sum + Math.round(strToMinor(r.annualStr) / 12),
    0,
  );
  const totalExpensesMinor = monthlyFixedMinor + selectedEverydayMinor + monthlySporadicMinor;
  const projectedSavingsMinor = monthlyNetMinor - totalExpensesMinor;
  const savingsRateBps =
    monthlyNetMinor > 0 ? Math.round((projectedSavingsMinor / monthlyNetMinor) * 10000) : 0;
  const allocatedInvestmentsMinor = allocations.reduce(
    (sum, a) => sum + strToMinor(a.monthlyStr),
    0,
  );
  const employeeFundedAllocatedMinor = allocations
    .filter((a) => a.source !== 'employer_match')
    .reduce((sum, a) => sum + strToMinor(a.monthlyStr), 0);
  const unallocatedCashMinor = projectedSavingsMinor - employeeFundedAllocatedMinor;

  const scheduleAutoSave = () => {
    if (!hydratedRef.current) return;
    setSaveState('saving');
    if (autoSaveTimerRef.current) clearTimeout(autoSaveTimerRef.current);
    autoSaveTimerRef.current = setTimeout(() => {
      saveModel.mutate({
        income_streams: incomes
          .filter((r) => r.name.trim())
          .map((r) => {
            const gross = strToMinor(r.amountStr);
            const taxBps = parseTaxBps(r.taxPctStr);
            return {
              id: r.id,
              name: r.name.trim(),
              cadence: r.cadence,
              amount_minor: gross,
              gross_monthly_minor: computeMonthlyEquivalent(gross, r.cadence),
              effective_tax_bps: taxBps,
              is_pretax: r.is_pretax,
              source_document_id: r.source_document_id,
              source_document_title: r.source_document_title,
              is_overridden: r.is_overridden,
            };
          }),
        fixed_expenses: fixedRows
          .filter((r) => r.name.trim())
          .map((r) => ({
            id: r.id,
            name: r.name.trim(),
            category: r.category.trim() || 'Fixed',
            monthly_amount_minor: strToMinor(r.amountStr),
          })),
        everyday_expenses: {
          low_minor: lowMinor,
          typical_minor: typicalMinor,
          high_minor: highMinor,
          categories: modelQuery.data?.everyday_expenses.categories ?? [],
        },
        sporadic_buckets: sporadicRows
          .filter((r) => r.name.trim())
          .map((r) => ({
            id: r.id,
            name: r.name.trim(),
            annual_amount_minor: strToMinor(r.annualStr),
          })),
        investment_allocations: allocations
          .filter((a) => a.label.trim())
          .map((a) => ({
            id: a.id,
            label: a.label.trim(),
            target_account_id: a.target_account_id || null,
            monthly_amount_minor: strToMinor(a.monthlyStr),
            source: a.source,
            source_document_id: a.source_document_id,
            source_document_title: a.source_document_title,
            is_overridden: a.is_overridden,
          })),
      });
    }, 700);
  };

  // Trigger 700ms debounced auto-save whenever model rows change after hydration
  useEffect(() => {
    scheduleAutoSave();
    return () => {
      if (autoSaveTimerRef.current) clearTimeout(autoSaveTimerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incomes, fixedRows, everydayLow, everydayTypical, everydayHigh, sporadicRows, allocations]);

  const accounts = accountsQuery.data?.accounts ?? [];
  const allocPct =
    projectedSavingsMinor > 0
      ? Math.min(100, Math.round((employeeFundedAllocatedMinor / projectedSavingsMinor) * 100))
      : 0;
  const mult = displayCadence === 'annual' ? 12 : displayCadence === 'quarterly' ? 3 : 1;
  const unitSuffix = displayCadence === 'annual' ? '/yr' : displayCadence === 'quarterly' ? '/qtr' : '/mo';
  const cadenceTitle =
    displayCadence === 'annual' ? 'Annual' : displayCadence === 'quarterly' ? 'Quarterly' : 'Monthly';

  return (
    <div className="space-y-5" data-testid="cashflow-modeler">
      {/* Header Status Pill (Auto-save) + Cadence Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Changes auto-save &amp; sync directly to your Forecast account inflows
        </div>
        <div className="flex items-center gap-3 text-xs">
          <SegmentedControl
            ariaLabel="Spend bucket cadence"
            value={displayCadence}
            onChange={setDisplayCadence}
            options={[
              { value: 'monthly', label: 'Monthly' },
              { value: 'quarterly', label: 'Quarterly' },
              { value: 'annual', label: 'Annual' },
            ]}
          />
          {saveState === 'saving' && (
            <span
              data-testid="cashflow-autosave-status"
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium"
              style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
            >
              <Loader2 className="h-3 w-3 animate-spin" />
              <span>Saving…</span>
            </span>
          )}
          {saveState === 'saved' && (
            <span
              data-testid="cashflow-autosave-status"
              className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium"
              style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
            >
              <Check className="h-3 w-3" />
              <span>Saved</span>
            </span>
          )}
        </div>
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

      <IncomeReconciliationBanner
        reconciliation={modelQuery.data?.income_reconciliation}
        onNavigate={onNavigate}
      />

      <CashflowWaterfallStrip
        cadenceTitle={cadenceTitle}
        everydayScenario={everydayScenario}
        mult={mult}
        projectedSavingsMinor={projectedSavingsMinor}
        savingsRateBps={savingsRateBps}
        monthlyGrossMinor={monthlyGrossMinor}
        monthlyTaxMinor={monthlyTaxMinor}
        monthlyNetMinor={monthlyNetMinor}
        totalExpensesMinor={totalExpensesMinor}
        employeeInvestedMinor={employeeFundedAllocatedMinor}
        employerMatchMinor={Math.max(0, allocatedInvestmentsMinor - employeeFundedAllocatedMinor)}
        unallocatedCashMinor={unallocatedCashMinor}
      />

      <YtdModelSuggestionsPanel
        ytd={ytdQuery.data}
        onOpenDocument={openCitedDocument}
        onApplyModeledValues={() => {
          const ytd = ytdQuery.data;
          if (!ytd) return;
          setIncomes((prev) => {
            const next = [...prev];
            for (const item of ytd.income_items) {
              const idx = next.findIndex(
                (r) =>
                  r.name.trim().toLowerCase() === item.name.trim().toLowerCase() ||
                  (item.source_document_id &&
                    r.source_document_id === item.source_document_id &&
                    r.name.trim().toLowerCase().includes(item.name.trim().toLowerCase())),
              );
              if (idx >= 0 && next[idx]!.is_overridden) continue;
              const updated: IncomeRow = {
                id: idx >= 0 ? next[idx]!.id : generateClientId(),
                name: item.name,
                cadence: item.cadence,
                amountStr: minorToStr(item.monthly_amount_minor),
                taxPctStr: formatTaxPctStr(item.effective_tax_bps),
                is_pretax: false,
                source_document_id: item.source_document_id ?? null,
                source_document_title: item.source_document_title ?? null,
                is_overridden: false,
              };
              if (idx >= 0) next[idx] = updated;
              else next.push(updated);
            }
            return next;
          });
          setAllocations((prev) => {
            const next = [...prev];
            for (const item of ytd.contribution_items) {
              const idx = next.findIndex(
                (r) =>
                  r.source === item.source &&
                  r.label.trim().toLowerCase() === item.label.trim().toLowerCase(),
              );
              if (idx >= 0 && next[idx]!.is_overridden) continue;
              const updated: AllocationRow = {
                id: idx >= 0 ? next[idx]!.id : generateClientId(),
                label: item.label,
                target_account_id: item.target_account_id ?? '',
                monthlyStr: minorToStr(item.monthly_amount_minor),
                source: item.source,
                source_document_id: item.source_document_id ?? null,
                source_document_title: item.source_document_title ?? null,
                is_overridden: false,
              };
              if (idx >= 0) next[idx] = updated;
              else next.push(updated);
            }
            return next;
          });
        }}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* 1. W-2 Gross / Tax Cut / Net Take-Home */}
        <section
          id="cf-section-income"
          className={`rounded-[14px] border p-5 space-y-3 transition-shadow ${
            highlightedSection === 'income' ? 'ring-2 ring-[var(--brand-primary)]' : ''
          }`}
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold">1. W-2 &amp; Income Streams</h3>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Gross pay, effective tax %, and net take-home
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() =>
                setIncomes((prev) => [
                  ...prev,
                  {
                    id: generateClientId(),
                    name: 'New Income Stream',
                    cadence: 'monthly',
                    amountStr: '',
                    taxPctStr: '30.0',
                    is_pretax: false,
                    source_document_id: null,
                    source_document_title: null,
                    is_overridden: false,
                  },
                ])
              }
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add</span>
            </Button>
          </div>

          <div className="space-y-2">
            {incomes.map((row, idx) => {
              const grossEq = computeMonthlyEquivalent(strToMinor(row.amountStr), row.cadence);
              const taxBps = parseTaxBps(row.taxPctStr);
              const netEq = Math.round((grossEq * (10000 - taxBps)) / 10000);
              return (
                <div key={row.id} className="rounded-xl border p-2.5 space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                  <div className="grid grid-cols-12 gap-2 items-center">
                    <div className="col-span-4">
                      <TextInput
                        compact
                        placeholder="Source"
                        value={row.name}
                        onChange={(e) =>
                          setIncomes((prev) =>
                            prev.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)),
                          )
                        }
                      />
                    </div>
                    <div className="col-span-3">
                      <Select
                        compact
                        value={row.cadence}
                        onChange={(e) =>
                          setIncomes((prev) =>
                            prev.map((r, i) =>
                              i === idx ? { ...r, cadence: e.target.value as IncomeRow['cadence'] } : r,
                            ),
                          )
                        }
                      >
                        <option value="monthly">Monthly</option>
                        <option value="biweekly">Biweekly</option>
                        <option value="semi_monthly">Semi-Mo</option>
                        <option value="annual">Annual</option>
                      </Select>
                    </div>
                    <div className="col-span-3">
                      <CurrencyInput
                        compact
                        placeholder="Gross $"
                        value={row.amountStr}
                        onValueChange={(val) =>
                          setIncomes((prev) =>
                            prev.map((r, i) =>
                              i === idx
                                ? { ...r, amountStr: val, is_overridden: Boolean(r.source_document_id) || r.is_overridden }
                                : r,
                            ),
                          )
                        }
                      />
                    </div>
                    <div className="col-span-2 flex items-center gap-1">
                      <input
                        type="text"
                        aria-label={`Tax % for ${row.name}`}
                        value={row.taxPctStr}
                        onChange={(e) =>
                          setIncomes((prev) =>
                            prev.map((r, i) =>
                              i === idx
                                ? { ...r, taxPctStr: e.target.value, is_overridden: Boolean(r.source_document_id) || r.is_overridden }
                                : r,
                            ),
                          )
                        }
                        className="w-12 rounded border px-1.5 py-1 text-right text-xs tabular-nums text-slate-900 dark:text-slate-100"
                        style={{ borderColor: 'var(--border-strong)' }}
                      />
                      <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>%</span>
                      <button
                        type="button"
                        aria-label={`Remove ${row.name}`}
                        onClick={() => setIncomes((prev) => prev.filter((_, i) => i !== idx))}
                        className="p-1 cursor-pointer"
                        style={{ color: 'var(--status-error)' }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="text-[11px] flex flex-wrap items-center justify-between gap-2 px-1" style={{ color: 'var(--text-muted)' }}>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {row.source_document_id && (
                        <button
                          type="button"
                          onClick={() => openCitedDocument(row.source_document_id!)}
                          className="inline-flex items-center gap-1 hover:underline cursor-pointer"
                          style={{ color: 'var(--brand-primary)' }}
                        >
                          <FileText className="h-3 w-3" />
                          <span>{row.source_document_title ?? 'Source Document'}</span>
                        </button>
                      )}
                      {row.is_overridden && (
                        <>
                          <span
                            className="rounded px-1.5 py-0.5 text-[10px] font-semibold"
                            style={{ backgroundColor: 'rgba(217, 119, 6, 0.14)', color: '#B45309' }}
                          >
                            Overridden
                          </span>
                          {(() => {
                            const match = ytdQuery.data?.income_items.find(
                              (item) => item.name.trim().toLowerCase() === row.name.trim().toLowerCase(),
                            );
                            if (!match) return null;
                            return (
                              <button
                                type="button"
                                onClick={() =>
                                  setIncomes((prev) =>
                                    prev.map((r, i) =>
                                      i === idx
                                        ? {
                                            ...r,
                                            amountStr: minorToStr(match.monthly_amount_minor),
                                            taxPctStr: (match.effective_tax_bps / 100).toFixed(1),
                                            is_overridden: false,
                                          }
                                        : r,
                                    ),
                                  )
                                }
                                className="inline-flex items-center gap-0.5 hover:underline cursor-pointer"
                                style={{ color: 'var(--text-secondary)' }}
                              >
                                <RotateCcw className="h-2.5 w-2.5" />
                                <span>Reset</span>
                              </button>
                            );
                          })()}
                        </>
                      )}
                    </div>
                    <span>
                      Net Take-Home:{' '}
                      <span className="font-semibold" style={{ color: 'var(--fin-gain)' }}>
                        <SensitiveValue kind="money" amountMinor={netEq} showCents={false} />/mo
                      </span>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* 2. Big Fixed Expenses */}
        <section
          id="cf-section-fixed"
          className={`rounded-[14px] border p-5 space-y-3 transition-shadow ${
            highlightedSection === 'fixed' ? 'ring-2 ring-[var(--brand-primary)]' : ''
          }`}
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">
                2. Big Fixed Expenses (
                <SensitiveValue kind="money" amountMinor={monthlyFixedMinor * mult} showCents={false} />
                {unitSuffix})
              </h3>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Mortgage/rent, childcare, utilities, insurance, auto
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {(() => {
                const existingNames = new Set(fixedRows.map((r) => r.name.trim().toLowerCase()));
                const missingRecurring = (actualsQuery.data?.recurring_candidates ?? []).filter(
                  (c) => !existingNames.has(c.name.trim().toLowerCase()),
                );
                if (missingRecurring.length === 0) return null;
                return (
                  <button
                    type="button"
                    data-testid="add-detected-recurring-bills"
                    onClick={() =>
                      setFixedRows((prev) => [
                        ...prev,
                        ...missingRecurring.map((c) => ({
                          id: generateClientId(),
                          name: c.name,
                          category: c.category || 'Bills',
                          amountStr: minorToStr(c.monthly_amount_minor),
                        })),
                      ])
                    }
                    className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer transition-colors"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--brand-primary)',
                    }}
                  >
                    <Plus className="h-3 w-3" />
                    <span>Add detected recurring bills ({missingRecurring.length})</span>
                  </button>
                );
              })()}
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  setFixedRows((prev) => [
                    ...prev,
                    { id: generateClientId(), name: 'Fixed Expense', category: 'Housing', amountStr: '' },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add</span>
              </Button>
            </div>
          </div>

          <div className="space-y-2">
            {fixedRows.map((row, idx) => (
              <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
                <div className="col-span-5">
                  <TextInput
                    compact
                    placeholder="Expense name"
                    value={row.name}
                    onChange={(e) =>
                      setFixedRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)),
                      )
                    }
                  />
                </div>
                <div className="col-span-3">
                  <TextInput
                    compact
                    placeholder="Category"
                    value={row.category}
                    onChange={(e) =>
                      setFixedRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, category: e.target.value } : r)),
                      )
                    }
                  />
                </div>
                <div className="col-span-3">
                  <CurrencyInput
                    compact
                    placeholder="0"
                    value={row.amountStr}
                    onValueChange={(val) =>
                      setFixedRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, amountStr: val } : r)),
                      )
                    }
                  />
                </div>
                <div className="col-span-1 flex justify-end">
                  <button
                    type="button"
                    aria-label={`Remove ${row.name}`}
                    onClick={() => setFixedRows((prev) => prev.filter((_, i) => i !== idx))}
                    className="p-1.5 cursor-pointer"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          {(recurringQuery.data?.outflows.length ?? 0) > 0 && (
            <div
              data-testid="plaid-recurring-strip"
              className="rounded-xl border px-3 py-2.5 space-y-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                  Plaid Recurring Bills &amp; Subscriptions
                </span>
                <span className="tabular-nums font-medium" style={{ color: 'var(--text-secondary)' }}>
                  Total:{' '}
                  <SensitiveValue
                    kind="money"
                    amountMinor={recurringQuery.data!.monthly_recurring_outflow_minor}
                    showCents={false}
                  />
                  /mo
                </span>
              </div>
              <div className="space-y-1.5">
                {recurringQuery.data!.outflows.map((stream) => {
                  const alreadyAdded = fixedRows.some(
                    (r) => r.name.trim().toLowerCase() === stream.merchant_name.trim().toLowerCase(),
                  );
                  return (
                    <div
                      key={stream.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface)',
                      }}
                    >
                      <div className="min-w-0">
                        <span className="font-medium">{stream.merchant_name}</span>
                        <span className="ml-2 text-[11px] capitalize" style={{ color: 'var(--text-muted)' }}>
                          {stream.frequency.toLowerCase()}
                          {stream.predicted_next_date ? ` · Next ${stream.predicted_next_date}` : ''}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="tabular-nums font-semibold">
                          <SensitiveValue
                            kind="money"
                            amountMinor={stream.average_amount_minor}
                            showCents={false}
                          />
                        </span>
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={alreadyAdded}
                          data-testid={`add-recurring-${stream.id}`}
                          onClick={() => {
                            const freq = stream.frequency.toUpperCase();
                            const monthlyMinor =
                              freq === 'WEEKLY'
                                ? Math.round((stream.average_amount_minor * 52) / 12)
                                : freq === 'BIWEEKLY'
                                  ? Math.round((stream.average_amount_minor * 26) / 12)
                                  : freq === 'SEMI_MONTHLY'
                                    ? stream.average_amount_minor * 2
                                    : freq === 'ANNUALLY'
                                      ? Math.round(stream.average_amount_minor / 12)
                                      : stream.average_amount_minor;
                            setFixedRows((prev) => [
                              ...prev,
                              {
                                id: generateClientId(),
                                name: stream.merchant_name,
                                category: stream.category_name || 'Bills',
                                amountStr: minorToStr(monthlyMinor),
                              },
                            ]);
                          }}
                        >
                          {alreadyAdded ? 'Added' : '+ Add'}
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>

        {/* 3. Everyday Small Expenses Range */}
        <section
          id="cf-section-everyday"
          className={`rounded-[14px] border p-5 space-y-4 transition-shadow ${
            highlightedSection === 'everyday' ? 'ring-2 ring-[var(--brand-primary)]' : ''
          }`}
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">
                3. Everyday Small Expenses Range (
                <SensitiveValue kind="money" amountMinor={selectedEverydayMinor * mult} showCents={false} />
                {unitSuffix})
              </h3>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Groceries, dining, coffee, shopping &amp; transit
              </p>
            </div>
            <SegmentedControl
              ariaLabel="Everyday spend scenario"
              value={everydayScenario}
              onChange={setEverydayScenario}
              options={[
                { value: 'low', label: 'Low' },
                { value: 'typical', label: 'Typical' },
                { value: 'high', label: 'High' },
              ]}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <CurrencyInput label="Low Month" placeholder="0" value={everydayLow} onValueChange={setEverydayLow} />
            <CurrencyInput label="Typical Month" placeholder="0" value={everydayTypical} onValueChange={setEverydayTypical} />
            <CurrencyInput label="High Month" placeholder="0" value={everydayHigh} onValueChange={setEverydayHigh} />
          </div>

          {actualsQuery.data && actualsQuery.data.transaction_count > 0 && (
            <div
              data-testid="actuals-suggestion-strip"
              className="rounded-xl border px-3 py-2.5 space-y-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                    From Your Actuals
                  </span>{' '}
                  · Actuals ({actualsQuery.data.months_analyzed} mo · {actualsQuery.data.transaction_count} txns):{' '}
                  <span className="tabular-nums font-medium">
                    Low{' '}
                    <SensitiveValue
                      kind="money"
                      amountMinor={actualsQuery.data.monthly_low_minor}
                      showCents={false}
                    />{' '}
                    · Typical{' '}
                    <SensitiveValue
                      kind="money"
                      amountMinor={actualsQuery.data.monthly_typical_minor}
                      showCents={false}
                    />{' '}
                    · High{' '}
                    <SensitiveValue
                      kind="money"
                      amountMinor={actualsQuery.data.monthly_high_minor}
                      showCents={false}
                    />
                  </span>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  data-testid="apply-actuals-btn"
                  onClick={() => {
                    const a = actualsQuery.data;
                    if (!a) return;
                    setEverydayLow(minorToStr(a.monthly_low_minor));
                    setEverydayTypical(minorToStr(a.monthly_typical_minor));
                    setEverydayHigh(minorToStr(a.monthly_high_minor));
                  }}
                >
                  Apply Actuals
                </Button>
              </div>
              {actualsQuery.data.categories.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {actualsQuery.data.categories.slice(0, 5).map((cat) => (
                    <span
                      key={cat.name}
                      className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] tabular-nums"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {cat.name}:{' '}
                      <SensitiveValue kind="money" amountMinor={cat.typical_minor} showCents={false} />
                      /mo
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* 4. Sporadic / Annual Buckets */}
        <section
          id="cf-section-sporadic"
          className={`rounded-[14px] border p-5 space-y-3 transition-shadow ${
            highlightedSection === 'sporadic' ? 'ring-2 ring-[var(--brand-primary)]' : ''
          }`}
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold">
                4. Sporadic &amp; Annual Buckets (
                <SensitiveValue kind="money" amountMinor={monthlySporadicMinor * mult} showCents={false} />
                {unitSuffix})
              </h3>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Travel, maintenance, gifts (amortized to /mo reserve)
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() =>
                setSporadicRows((prev) => [
                  ...prev,
                  { id: generateClientId(), name: 'Sporadic Bucket', annualStr: '' },
                ])
              }
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add</span>
            </Button>
          </div>

          <div className="space-y-2">
            {sporadicRows.map((row, idx) => {
              const monthlyReserve = Math.round(strToMinor(row.annualStr) / 12);
              return (
                <div key={row.id} className="grid grid-cols-12 gap-2 items-center">
                  <div className="col-span-5">
                    <TextInput
                      compact
                      placeholder="Bucket name"
                      value={row.name}
                      onChange={(e) =>
                        setSporadicRows((prev) =>
                          prev.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-4">
                    <CurrencyInput
                      compact
                      placeholder="Annual $"
                      value={row.annualStr}
                      onValueChange={(val) =>
                        setSporadicRows((prev) =>
                          prev.map((r, i) => (i === idx ? { ...r, annualStr: val } : r)),
                        )
                      }
                    />
                  </div>
                  <div className="col-span-2 text-right text-xs tabular-nums">
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                      style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <SensitiveValue kind="money" amountMinor={monthlyReserve} showCents={false} />/mo
                    </span>
                  </div>
                  <div className="col-span-1 flex justify-end">
                    <button
                      type="button"
                      aria-label={`Remove ${row.name}`}
                      onClick={() => setSporadicRows((prev) => prev.filter((_, i) => i !== idx))}
                      className="p-1.5 cursor-pointer"
                      style={{ color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>

      <InvestmentAllocationsCard
        allocations={allocations}
        setAllocations={setAllocations}
        accounts={accounts}
        allocatedInvestmentsMinor={allocatedInvestmentsMinor}
        employeeFundedAllocatedMinor={employeeFundedAllocatedMinor}
        projectedSavingsMinor={projectedSavingsMinor}
        allocPct={allocPct}
        mult={mult}
        unitSuffix={unitSuffix}
        inferredFlows={actualsQuery.data?.inferred_investment_flows}
        ytdContributionItems={ytdQuery.data?.contribution_items}
        onOpenDocument={openCitedDocument}
      />
    </div>
  );
}
