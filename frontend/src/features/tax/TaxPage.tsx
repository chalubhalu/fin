import { useEffect, useState, type FormEvent } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Calculator, CheckCircle2, ChevronDown, ChevronRight, Trash2 } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import type { NavRoute } from '../../components/layout/AppShell';
import { DatePicker } from '../../components/ui/DatePicker';
import {
  HouseholdSummaryResponseSchema,
  PaystubIngestResponseSchema,
  PaystubPreviewResponseSchema,
  PaystubsListResponseSchema,
  TaxEstimateResponseSchema,
  TaxJurisdictionsResponseSchema,
  TaxProfileSchema,
  type PaystubPreviewResponse,
} from '../../types/api';
import {
  DEFAULT_FILING_STATUSES,
  DEFAULT_US_STATES,
  findFilingStatusOption,
  findTaxStateOption,
} from '../../lib/tax-jurisdictions';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { InfoTooltip } from '../../components/ui/InfoTooltip';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { IncomeReconciliationBanner } from '../../components/ui/IncomeReconciliationBanner';
import { FederalStateTaxCard } from '../../components/widgets/FederalStateTaxCard';
import {
  TaxPacketInsightsList,
  TaxSubDocumentsList,
  documentPageHref,
} from '../../components/widgets/TaxPacketViewer';
import { TaxIntelligencePanel } from './TaxIntelligencePanel';
import { NumberInput } from '../../components/ui/NumberInput';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { formatBpsPercent, formatMinorToInputString, parseAmountToMinor } from '../../lib/money';
import { useUiStore } from '../../stores/ui-store';

export function TaxPage({
  initialTaxYear,
  onTaxYearChange,
  onNavigate,
}: {
  initialTaxYear?: number;
  onTaxYearChange?: (year: number) => void;
  onNavigate?: (route: NavRoute) => void;
} = {}) {
  const queryClient = useQueryClient();
  const [taxYear, setTaxYear] = useState(initialTaxYear ?? 2026);
  const [previewDoc, setPreviewDoc] = useState<{ id: string; page?: number | null } | null>(null);
  const [expandedKpi, setExpandedKpi] = useState<'gross' | 'liability' | 'withheld' | 'net' | null>(null);
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);
  const scope = useUiStore((s) => s.scope);

  const askTaxAdvisor = (prompt: string) => {
    const strategicPrompt = `${prompt} Quantify with my exact household dollar figures, rank 2–4 concrete levers by dollar/tax impact, and call out key tradeoffs.`;
    setPendingAdvisorPrompt(strategicPrompt);
    onNavigate?.('advisor');
  };

  useEffect(() => {
    if (initialTaxYear !== undefined) {
      setTaxYear(initialTaxYear);
    }
  }, [initialTaxYear]);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Tax profile editor
  const [filingStatus, setFilingStatus] = useState('mfj');
  const [taxState, setTaxState] = useState('CA');
  const [otherIncome, setOtherIncome] = useState('');
  const [itemizedDed, setItemizedDed] = useState('');
  const [priorFed, setPriorFed] = useState('');
  const [priorCa, setPriorCa] = useState('');
  const [quarterlyPaid, setQuarterlyPaid] = useState('');
  const [showStructuredFields, setShowStructuredFields] = useState(false);
  const [qualifiedDividends, setQualifiedDividends] = useState('');
  const [capitalLossCarryover, setCapitalLossCarryover] = useState('');
  const [stcg, setStcg] = useState('');
  const [ltcg, setLtcg] = useState('');
  const [interestIncome, setInterestIncome] = useState('');
  const [mortgageInterest, setMortgageInterest] = useState('');
  const [propertyTax, setPropertyTax] = useState('');
  const [charitableContributions, setCharitableContributions] = useState('');

  // Paystub ingest form
  const [partnerId, setPartnerId] = useState('');
  const [employer, setEmployer] = useState('');
  const [payDate, setPayDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [ytdGross, setYtdGross] = useState('');
  const [ytdFed, setYtdFed] = useState('');
  const [ytdCa, setYtdCa] = useState('');
  const [ytd401k, setYtd401k] = useState('');
  const [ytdHsa, setYtdHsa] = useState('');
  const [periodsPerYear, setPeriodsPerYear] = useState('24');
  const [periodsElapsed, setPeriodsElapsed] = useState(() => {
    const now = new Date();
    const est = Math.ceil(((now.getMonth() + 1) / 12) * 24);
    return String(Math.max(1, Math.min(24, est)));
  });
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  const [pdfPreview, setPdfPreview] = useState<PaystubPreviewResponse | null>(null);
  const [scanningPdf, setScanningPdf] = useState(false);

  const householdQuery = useQuery({
    queryKey: ['household', 'summary'],
    queryFn: () =>
      apiRequest('/api/v1/household/summary', { schema: HouseholdSummaryResponseSchema }),
  });

  const jurisdictionsQuery = useQuery({
    queryKey: ['tax', 'jurisdictions'],
    queryFn: () =>
      apiRequest('/api/v1/tax/jurisdictions', { schema: TaxJurisdictionsResponseSchema }),
    retry: false,
  });

  const filingStatusOptions = jurisdictionsQuery.data?.filing_statuses ?? DEFAULT_FILING_STATUSES;
  const taxStateOptions = jurisdictionsQuery.data?.states ?? DEFAULT_US_STATES;

  const profileQuery = useQuery({
    queryKey: ['tax', 'profile', taxYear, scope],
    queryFn: () =>
      apiRequest(`/api/v1/tax/profile?tax_year=${taxYear}&scope=${scope}`, {
        schema: TaxProfileSchema,
      }),
  });

  const paystubsQuery = useQuery({
    queryKey: ['tax', 'paystubs'],
    queryFn: () => apiRequest('/api/v1/tax/paystubs', { schema: PaystubsListResponseSchema }),
  });

  const estimateQuery = useQuery({
    queryKey: ['tax', 'estimate', taxYear, scope],
    placeholderData: keepPreviousData,
    queryFn: () =>
      apiRequest(`/api/v1/tax/estimate?tax_year=${taxYear}&scope=${scope}`, {
        schema: TaxEstimateResponseSchema,
      }),
  });

  useEffect(() => {
    const p = profileQuery.data;
    if (!p) return;
    if (p.filing_status) setFilingStatus(p.filing_status);
    if (p.state) setTaxState(p.state);
    setOtherIncome(
      p.other_income_minor
        ? formatCurrencyInputDisplay(formatMinorToInputString(p.other_income_minor))
        : '',
    );
    setItemizedDed(
      p.itemized_deductions_minor
        ? formatCurrencyInputDisplay(formatMinorToInputString(p.itemized_deductions_minor))
        : '',
    );
    setPriorFed(
      p.prior_year_fed_tax_minor
        ? formatCurrencyInputDisplay(formatMinorToInputString(p.prior_year_fed_tax_minor))
        : '',
    );
    const priorStateMinor = p.prior_year_state_tax_minor ?? p.prior_year_ca_tax_minor;
    setPriorCa(
      priorStateMinor
        ? formatCurrencyInputDisplay(formatMinorToInputString(priorStateMinor))
        : '',
    );
    setQuarterlyPaid(
      p.quarterly_payments_made_minor
        ? formatCurrencyInputDisplay(formatMinorToInputString(p.quarterly_payments_made_minor))
        : '',
    );
    const fmtOpt = (val?: number | null) =>
      val ? formatCurrencyInputDisplay(formatMinorToInputString(val)) : '';
    setQualifiedDividends(fmtOpt(p.qualified_dividends_minor));
    setCapitalLossCarryover(fmtOpt(p.capital_loss_carryover_minor));
    setStcg(fmtOpt(p.short_term_cap_gains_minor));
    setLtcg(fmtOpt(p.long_term_cap_gains_minor));
    setInterestIncome(fmtOpt(p.interest_income_minor));
    setMortgageInterest(fmtOpt(p.mortgage_interest_minor));
    setPropertyTax(fmtOpt(p.property_tax_minor));
    setCharitableContributions(fmtOpt(p.charitable_contributions_minor));
  }, [profileQuery.data]);

  const invalidateTax = () => {
    void queryClient.invalidateQueries({ queryKey: ['tax'] });
  };

  const activeFsOpt = findFilingStatusOption(
    profileQuery.data?.filing_status ?? filingStatus,
    filingStatusOptions,
  );
  const activeStateOpt = findTaxStateOption(
    profileQuery.data?.state ?? taxState,
    taxStateOptions,
  );

  const saveProfile = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiRequest('/api/v1/tax/profile', { method: 'PUT', body, schema: TaxProfileSchema }),
    onSuccess: (saved) => {
      invalidateTax();
      setError(null);
      const fsShort = findFilingStatusOption(saved.filing_status, filingStatusOptions).short_label;
      const stName = findTaxStateOption(saved.state, taxStateOptions).name;
      setStatusMsg(`Tax profile saved (${fsShort} · ${stName}).`);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save tax profile.'),
  });

  const deletePaystub = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/tax/paystubs/${id}`, { method: 'DELETE' }),
    onSuccess: () => invalidateTax(),
  });

  const handleSaveProfile = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;
    const priorStateMinor = toMinor(priorCa);
    saveProfile.mutate({
      tax_year: taxYear,
      filing_status: filingStatus,
      state: taxState,
      dependents_count: profileQuery.data?.dependents_count ?? 0,
      other_income_minor: toMinor(otherIncome),
      itemized_deductions_minor: toMinor(itemizedDed),
      prior_year_fed_tax_minor: toMinor(priorFed),
      prior_year_ca_tax_minor: priorStateMinor,
      prior_year_state_tax_minor: priorStateMinor,
      quarterly_payments_made_minor: toMinor(quarterlyPaid),
      qualified_dividends_minor: toMinor(qualifiedDividends),
      capital_loss_carryover_minor: toMinor(capitalLossCarryover),
      short_term_cap_gains_minor: toMinor(stcg),
      long_term_cap_gains_minor: toMinor(ltcg),
      interest_income_minor: toMinor(interestIncome),
      mortgage_interest_minor: toMinor(mortgageInterest),
      property_tax_minor: toMinor(propertyTax),
      charitable_contributions_minor: toMinor(charitableContributions),
    });
  };

  const handlePreviewPdf = async (file: File | null) => {
    setPdfFile(file);
    setPdfPreview(null);
    setError(null);
    setStatusMsg(null);
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) {
      setError('PDF exceeds 10 MB limit.');
      return;
    }
    const fd = new FormData();
    fd.append('file', file);
    setScanningPdf(true);
    try {
      const res = await apiRequest('/api/v1/tax/paystubs/preview', {
        method: 'POST',
        formData: fd,
        schema: PaystubPreviewResponseSchema,
      });
      setPdfPreview(res);
      if (res.employer_name) setEmployer(res.employer_name);
      if (res.pay_date) setPayDate(res.pay_date);
      if (res.ytd_gross_minor != null) {
        setYtdGross(formatCurrencyInputDisplay(formatMinorToInputString(res.ytd_gross_minor)));
      }
      if (res.ytd_fed_withheld_minor != null) {
        setYtdFed(formatCurrencyInputDisplay(formatMinorToInputString(res.ytd_fed_withheld_minor)));
      }
      if (res.ytd_ca_withheld_minor != null) {
        setYtdCa(formatCurrencyInputDisplay(formatMinorToInputString(res.ytd_ca_withheld_minor)));
      }
      if (res.ytd_pretax_401k_minor != null) {
        setYtd401k(formatCurrencyInputDisplay(formatMinorToInputString(res.ytd_pretax_401k_minor)));
      }
      if (res.ytd_pretax_hsa_minor != null) {
        setYtdHsa(formatCurrencyInputDisplay(formatMinorToInputString(res.ytd_pretax_hsa_minor)));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to parse PDF paystub.');
    } finally {
      setScanningPdf(false);
    }
  };

  const handleIngestPaystub = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    const targetPartner = partnerId || householdQuery.data?.members[0]?.id;
    if (!targetPartner) {
      setError('Select a household partner.');
      return;
    }

    const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;

    try {
      if (pdfFile) {
        if (pdfFile.size > 10 * 1024 * 1024) {
          setError('PDF exceeds 10 MB limit.');
          return;
        }
        const fd = new FormData();
        fd.append('file', pdfFile);
        fd.append('partner_user_id', targetPartner);
        fd.append('pay_date', payDate);
        if (employer.trim()) fd.append('employer_name', employer.trim());
        if (ytdGross.trim()) fd.append('ytd_gross_minor', String(toMinor(ytdGross)));
        if (ytdFed.trim()) fd.append('ytd_fed_withheld_minor', String(toMinor(ytdFed)));
        if (ytdCa.trim()) fd.append('ytd_ca_withheld_minor', String(toMinor(ytdCa)));
        if (ytd401k.trim()) fd.append('ytd_pretax_401k_minor', String(toMinor(ytd401k)));
        if (ytdHsa.trim()) fd.append('ytd_pretax_hsa_minor', String(toMinor(ytdHsa)));
        fd.append('pay_periods_per_year', periodsPerYear || '24');
        fd.append('periods_elapsed', periodsElapsed || '20');

        const res = await apiRequest('/api/v1/tax/paystubs/ingest', {
          method: 'POST',
          formData: fd,
          schema: PaystubIngestResponseSchema,
        });
        setStatusMsg(
          `Ingested PDF paystub (${res.extracted_fields.length} field(s) extracted).`,
        );
      } else {
        await apiRequest('/api/v1/tax/paystubs/ingest', {
          method: 'POST',
          body: {
            partner_user_id: targetPartner,
            source_type: 'manual',
            employer_name: employer.trim() || null,
            pay_date: payDate,
            ytd_gross_minor: toMinor(ytdGross),
            ytd_fed_withheld_minor: toMinor(ytdFed),
            ytd_ca_withheld_minor: toMinor(ytdCa),
            ytd_pretax_401k_minor: toMinor(ytd401k),
            ytd_pretax_hsa_minor: toMinor(ytdHsa),
            ytd_529_minor: 0,
            pay_periods_per_year: Number(periodsPerYear) || 24,
            periods_elapsed: Number(periodsElapsed) || 20,
          },
          schema: PaystubIngestResponseSchema,
        });
        setStatusMsg('Saved manual YTD paystub snapshot.');
      }
      setPdfFile(null);
      setPdfPreview(null);
      setYtdGross('');
      setYtdFed('');
      setYtdCa('');
      setYtd401k('');
      setYtdHsa('');
      invalidateTax();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to ingest paystub.');
    }
  };

  const est = estimateQuery.data;
  const estFsShort = est?.filing_status_short ?? activeFsOpt.short_label;
  const estStateCode = est?.state_code ?? activeStateOpt.code;
  const estStateName = est?.state_name ?? activeStateOpt.name;
  const estStateAgency = est?.state_agency ?? activeStateOpt.agency;
  const isNonUs = (est?.tax_regime ?? (activeFsOpt.code === 'non_us' ? 'non_us' : 'us')) === 'non_us';
  const hasStateTax = (est?.state_tax_type ?? activeStateOpt.tax_type) !== 'none' && !isNonUs;
  const inputCls =
    'w-full rounded-lg border px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400';

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">
            {est?.filed_return != null &&
            (est?.data_source === 'filed_return' || taxYear < new Date().getFullYear())
              ? `Filed ${taxYear} Tax Position`
              : `Estimated ${taxYear} Tax Position`}
          </h2>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            {estFsShort} · {estStateName}
          </p>
        </div>
        <select
          aria-label="Tax Year"
          value={taxYear}
          onChange={(e) => {
            const yr = Number(e.target.value);
            setTaxYear(yr);
            onTaxYearChange?.(yr);
          }}
          className="rounded-lg border px-3 py-1.5 text-sm text-slate-900 dark:text-slate-100"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
        >
          {Array.from(
            new Set([
              ...(estimateQuery.data?.available_tax_years ?? [
                new Date().getFullYear() - 1,
                new Date().getFullYear(),
              ]),
              taxYear,
            ]),
          )
            .sort((a, b) => a - b)
            .map((yr) => (
              <option key={yr} value={yr}>
                {yr}
              </option>
            ))}
        </select>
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
        reconciliation={est?.income_reconciliation}
        onNavigate={onNavigate}
      />
      {statusMsg && (
        <div
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
        >
          {statusMsg}
        </div>
      )}

      {est?.filed_return && (() => {
        const fr = est.filed_return;
        const a = fr.actuals;
        const fedRefund = a.fed_refund_minor ?? 0;
        const fedOwed = a.fed_owed_minor ?? 0;
        const caRefund = a.ca_refund_minor ?? 0;
        const caOwed = a.ca_owed_minor ?? 0;
        const netRefundOrOwed = fedRefund + caRefund - (fedOwed + caOwed);
        const isRefund = netRefundOrOwed >= 0;
        const safeHarborTotal =
          (a.safe_harbor_fed_110_minor ?? 0) + (a.safe_harbor_ca_110_minor ?? 0);

        return (
          <section
            data-testid="filed-return-card"
            className="rounded-[14px] border p-5 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-card)',
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold">
                  Filed {fr.tax_year ?? taxYear} Tax Return &amp; Supporting Packet
                </h3>
                <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  {fr.document_title}
                  {fr.page_count > 0 ? ` · ${fr.page_count} pages` : ''}
                  {fr.sub_documents.length > 0
                    ? ` · ${fr.sub_documents.length} sub-document(s)`
                    : ''}
                </p>
              </div>
              <a
                href={documentPageHref(fr.document_id, 1)}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => {
                  e.preventDefault();
                  setPreviewDoc({ id: fr.document_id, page: 1 });
                }}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium hover:opacity-85"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--brand-primary)' }}
              >
                <span>Open Packet PDF</span>
              </a>
            </div>

            {(fr.validation_warnings?.length ?? 0) > 0 && (
              <div
                data-testid="filed-return-rsi-warnings"
                className="flex flex-wrap items-start justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.45)',
                  backgroundColor: 'rgba(245, 158, 11, 0.09)',
                  color: 'var(--text-primary)',
                }}
              >
                <div className="space-y-1 min-w-0 flex-1">
                  <div className="font-semibold" style={{ color: 'var(--status-stale)' }}>
                    Filed-Return Extraction Warning
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    {fr.validation_warnings?.map((w, idx) => (
                      <li key={`${w.code}-${idx}`}>{w.message}</li>
                    ))}
                  </ul>
                </div>
                <button
                  type="button"
                  onClick={() => setPreviewDoc({ id: fr.document_id, page: 1 })}
                  className="rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer shrink-0 hover:opacity-85"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                    color: 'var(--brand-primary)',
                  }}
                >
                  Inspect Packet PDF
                </button>
              </div>
            )}

            {/* Federal & CA Actuals Summary Strip */}
            <div
              className="grid grid-cols-2 md:grid-cols-5 gap-3 rounded-xl border p-3.5"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Federal AGI
                </div>
                <div className="text-sm font-semibold mt-0.5 tabular-nums" data-testid="filed-fed-agi">
                  {a.fed_agi_minor != null ? (
                    <SensitiveValue kind="money" amountMinor={a.fed_agi_minor} showCents={false} />
                  ) : (
                    '—'
                  )}
                </div>
              </div>

              <div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Federal Total Tax
                </div>
                <div className="text-sm font-semibold mt-0.5 tabular-nums" data-testid="filed-fed-tax">
                  {a.fed_total_tax_minor != null ? (
                    <SensitiveValue kind="money" amountMinor={a.fed_total_tax_minor} showCents={false} />
                  ) : (
                    '—'
                  )}
                </div>
                {a.fed_effective_rate_bps != null && (
                  <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    Eff. {formatBpsPercent(a.fed_effective_rate_bps, false)}
                  </div>
                )}
              </div>

              <div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  {estStateCode} Total Tax
                </div>
                <div className="text-sm font-semibold mt-0.5 tabular-nums" data-testid="filed-ca-tax">
                  {a.ca_total_tax_minor != null ? (
                    <SensitiveValue kind="money" amountMinor={a.ca_total_tax_minor} showCents={false} />
                  ) : (
                    '—'
                  )}
                </div>
                {a.ca_effective_rate_bps != null && (
                  <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                    Eff. {formatBpsPercent(a.ca_effective_rate_bps, false)}
                  </div>
                )}
              </div>

              <div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  {isRefund ? 'Refund' : 'Owed'} ({hasStateTax ? `Fed + ${estStateCode}` : 'Federal'})
                </div>
                <div
                  className="text-sm font-semibold mt-0.5 tabular-nums"
                  data-testid="filed-refund-owed"
                  style={{ color: isRefund ? 'var(--fin-gain)' : 'var(--fin-loss)' }}
                >
                  <SensitiveValue
                    kind="money"
                    amountMinor={Math.abs(netRefundOrOwed)}
                    showCents={false}
                  />
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  {isRefund ? 'Net Refund' : 'Net Owed'}
                </div>
              </div>

              <div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  Next-Year 110% Safe Harbor
                </div>
                <div className="text-sm font-semibold mt-0.5 tabular-nums" data-testid="filed-safe-harbor">
                  <SensitiveValue kind="money" amountMinor={safeHarborTotal} showCents={false} />
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  Fed{' '}
                  <SensitiveValue
                    kind="money"
                    amountMinor={a.safe_harbor_fed_110_minor ?? 0}
                    showCents={false}
                  />
                  {hasStateTax && estStateCode && estStateCode !== 'NONE' && (
                    <>
                      {' '}
                      · {estStateCode}{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={a.safe_harbor_ca_110_minor ?? 0}
                        showCents={false}
                      />
                    </>
                  )}
                </div>
              </div>
            </div>

            <TaxPacketInsightsList
              documentId={fr.document_id}
              insights={fr.insights}
              onOpenDocument={(docId, page) => setPreviewDoc({ id: docId, page: page ?? null })}
            />
            <TaxSubDocumentsList
              documentId={fr.document_id}
              subDocuments={fr.sub_documents}
              defaultExpanded={false}
              onOpenDocument={(docId, page) => setPreviewDoc({ id: docId, page: page ?? null })}
            />
          </section>
        );
      })()}

      {est?.filed_return && (paystubsQuery.data?.paystubs.length ?? 0) === 0 && (
        <div
          data-testid="derived-from-filed-return-badge"
          className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium"
          style={{
            backgroundColor: 'var(--status-fresh-bg)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--status-fresh)',
          }}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          <span>
            Derived from Filed {est.filed_return.tax_year ?? taxYear} Return Actuals
          </span>
        </div>
      )}

      {/* Estimate Summary KPIs */}
      {est &&
        est.filed_return == null &&
        est.status !== 'ready' &&
        (est.status === 'needs_setup' ||
          (est.annualized_gross_minor === 0 &&
            (paystubsQuery.data?.paystubs.length ?? 0) === 0)) && (
        <div
          data-testid="tax-needs-setup-banner"
          className="rounded-xl border px-4 py-3 text-xs"
          style={{
            backgroundColor: 'var(--status-stale-bg)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--status-stale)',
          }}
        >
          <strong>Profile incomplete:</strong> Add a paystub or W-2 (PDF or manual YTD) below to
          unlock your annualized {isNonUs ? 'income summary' : `Federal${hasStateTax ? ` & ${estStateName}` : ''} (${estFsShort}) quarterly tax estimate`}.
        </div>
      )}

      {est && (
        <>
          <FederalStateTaxCard estimate={est} />

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <button
              type="button"
              data-testid="tax-kpi-gross"
              aria-expanded={expandedKpi === 'gross'}
              onClick={() => setExpandedKpi((prev) => (prev === 'gross' ? null : 'gross'))}
              className="rounded-[14px] border p-4 text-left cursor-pointer hover:opacity-90 transition-opacity"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: expandedKpi === 'gross' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                <span>Annualized Gross / AGI</span>
                {expandedKpi === 'gross' ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                )}
              </div>
              <div className="text-xl font-semibold mt-1">
                <SensitiveValue kind="money" amountMinor={est.annualized_gross_minor} showCents={false} />
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                AGI: <SensitiveValue kind="money" amountMinor={est.agi_minor} showCents={false} />
              </div>
            </button>

            <button
              type="button"
              data-testid="tax-kpi-liability"
              aria-expanded={expandedKpi === 'liability'}
              onClick={() => setExpandedKpi((prev) => (prev === 'liability' ? null : 'liability'))}
              className="rounded-[14px] border p-4 text-left cursor-pointer hover:opacity-90 transition-opacity"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: expandedKpi === 'liability' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                <span>Total Liability ({isNonUs ? 'Exempt' : hasStateTax ? `Fed + ${estStateCode}` : 'Federal Only'})</span>
                {expandedKpi === 'liability' ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                )}
              </div>
              <div className="text-xl font-semibold mt-1" data-testid="tax-total-liability">
                <SensitiveValue kind="money" amountMinor={est.total_liability_minor} showCents={false} />
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Fed <SensitiveValue kind="money" amountMinor={est.fed_liability_minor} showCents={false} />
                {hasStateTax ? (
                  <>
                    {' '}· {estStateCode}{' '}
                    <SensitiveValue
                      kind="money"
                      amountMinor={est.state_liability_minor ?? est.ca_liability_minor}
                      showCents={false}
                    />
                  </>
                ) : (
                  <> · No State Tax</>
                )}
              </div>
            </button>

            <button
              type="button"
              data-testid="tax-kpi-withheld"
              aria-expanded={expandedKpi === 'withheld'}
              onClick={() => setExpandedKpi((prev) => (prev === 'withheld' ? null : 'withheld'))}
              className="rounded-[14px] border p-4 text-left cursor-pointer hover:opacity-90 transition-opacity"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: expandedKpi === 'withheld' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                <span>Projected Withholding</span>
                {expandedKpi === 'withheld' ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                )}
              </div>
              <div className="text-xl font-semibold mt-1" style={{ color: 'var(--fin-gain)' }}>
                <SensitiveValue
                  kind="money"
                  amountMinor={est.projected_total_withheld_minor}
                  showCents={false}
                />
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Safe Harbor: <SensitiveValue kind="money" amountMinor={est.safe_harbor_target_minor} showCents={false} />
              </div>
            </button>

            <div
              className="rounded-[14px] border p-4"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: expandedKpi === 'net' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-1 text-xs" style={{ color: 'var(--text-muted)' }}>
                <button
                  type="button"
                  data-testid="tax-kpi-net"
                  aria-expanded={expandedKpi === 'net'}
                  onClick={() => setExpandedKpi((prev) => (prev === 'net' ? null : 'net'))}
                  className="flex items-center gap-1 text-left cursor-pointer hover:opacity-85 min-w-0"
                >
                  <span className="leading-tight">{est.net_balance_due_minor < 0 ? 'Estimated Refund' : 'Net Balance Due'}</span>
                  {expandedKpi === 'net' ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                  )}
                </button>
                <InfoTooltip
                  label="Net Balance Due vs Safe Harbor"
                  content="Net Balance Due (or Estimated Refund if negative) is estimated total tax minus projected withholding. Safe Harbor is the minimum required (100%–110% of prior-year tax or 90% of current-year tax) to avoid underpayment penalties."
                  align="right"
                  testId="tax-net-due-info"
                />
              </div>
              <div
                className="text-xl font-semibold mt-1 cursor-pointer"
                data-testid="tax-net-due"
                onClick={() => setExpandedKpi((prev) => (prev === 'net' ? null : 'net'))}
                style={{
                  color: est.net_balance_due_minor > 0 ? 'var(--fin-loss)' : 'var(--fin-gain)',
                }}
              >
                <SensitiveValue
                  kind="money"
                  amountMinor={
                    est.net_balance_due_minor < 0
                      ? Math.abs(est.net_balance_due_minor)
                      : est.net_balance_due_minor
                  }
                  showCents={false}
                />
              </div>
              <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-secondary)' }}>
                Safe-harbor gap:{' '}
                <SensitiveValue kind="money" amountMinor={est.safe_harbor_gap_minor} showCents={false} />
              </div>
            </div>
          </div>

          {expandedKpi && (
            <div
              data-testid="tax-kpi-drawer"
              className="rounded-[14px] border p-4 space-y-3 text-xs"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--brand-primary)' }}
            >
              {expandedKpi === 'gross' && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-sm">Gross Income &amp; AGI Breakdown ({taxYear})</div>
                    <button
                      type="button"
                      onClick={() =>
                        askTaxAdvisor(
                          `Analyze my ${taxYear} gross income, pre-tax 401(k)/HSA deductions, and Federal vs ${estStateCode} AGI bridge. Where can I reduce taxable AGI?`,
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
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>W-2 / Paystub Gross</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.income_breakdown?.w2_gross_total_minor ?? est.annualized_gross_minor} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Other / Invest Income</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.income_breakdown?.other_income_minor ?? 0} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Pre-Tax 401(k)</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.pretax_401k_minor ?? est.pretax_deductions_minor} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Pre-Tax HSA</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.pretax_hsa_minor ?? 0} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Sec 125 Health / FSA</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.pretax_health_fsa_minor ?? 0} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Employer 401(k) Match</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.employer_401k_match_minor ?? 0} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>After-Tax 401(k) (MBDR)</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.aftertax_401k_minor ?? 0} showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Federal AGI</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.agi_minor} showCents={false} /></div>
                    </div>
                  </div>
                  {est.hsa_state_nonconforming && (
                    <div className="text-[11px]" style={{ color: 'var(--status-stale)' }}>
                      Note: {estStateCode} does not conform to Federal HSA pre-tax treatment — HSA contributions are added back to State AGI.
                    </div>
                  )}
                </>
              )}

              {expandedKpi === 'liability' && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-sm">Tax Liability Breakdown ({taxYear})</div>
                    <button
                      type="button"
                      onClick={() =>
                        askTaxAdvisor(
                          `Explain my ${taxYear} Federal regular tax, LTCG tax, Schedule 2 surtaxes (NIIT & Additional Medicare), ${estStateCode} tax, and FICA breakdown.`,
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
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Federal Regular Tax</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.fed_regular_tax_minor ?? est.fed_liability_minor} showCents={false} /></div>
                    </div>
                    {(est.fed_ltcg_tax_minor ?? 0) > 0 && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>Federal LTCG Tax</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.fed_ltcg_tax_minor ?? 0} showCents={false} /></div>
                      </div>
                    )}
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Schedule 2 (NIIT + Addl Med)</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.schedule_2_total_minor ?? ((est.niit_minor ?? 0) + (est.additional_medicare_minor ?? 0))} showCents={false} /></div>
                    </div>
                    {hasStateTax && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>{estStateCode} State Tax</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.state_liability_minor ?? est.ca_liability_minor} showCents={false} /></div>
                      </div>
                    )}
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>FICA (SS + Medicare)</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.fica_total_liability_minor ?? ((est.ss_liability_minor ?? 0) + (est.medicare_liability_minor ?? 0))} showCents={false} /></div>
                    </div>
                    {est.marginal_rates && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>Combined Marginal Rate</div>
                        <div className="font-semibold">{formatBpsPercent(est.marginal_rates.combined_ordinary_marginal_bps)}</div>
                      </div>
                    )}
                  </div>
                </>
              )}

              {expandedKpi === 'withheld' && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-sm">Withholding &amp; Safe Harbor Split ({taxYear})</div>
                    <button
                      type="button"
                      onClick={() =>
                        askTaxAdvisor(
                          `Review my ${taxYear} Federal and ${estStateCode} withholding vs safe harbor targets and tell me if I need quarterly estimated payments or W-4 changes.`,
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
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Federal Withheld</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.projected_fed_withheld_minor} showCents={false} /></div>
                    </div>
                    {(est.additional_medicare_withheld_credit_minor ?? 0) > 0 && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>Form 1040 Line 25c Credit</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.additional_medicare_withheld_credit_minor ?? 0} showCents={false} /></div>
                      </div>
                    )}
                    {hasStateTax && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>{estStateCode} Withheld</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.projected_state_withheld_minor ?? est.projected_ca_withheld_minor} showCents={false} /></div>
                      </div>
                    )}
                    {est.federal_safe_harbor && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>IRS Safe Harbor Target</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.federal_safe_harbor.target_minor} showCents={false} /></div>
                      </div>
                    )}
                    {est.state_safe_harbor && hasStateTax && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>{estStateCode} Safe Harbor Target</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.state_safe_harbor.target_minor} showCents={false} /></div>
                      </div>
                    )}
                  </div>
                </>
              )}

              {expandedKpi === 'net' && (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-sm">
                      {est.net_balance_due_minor < 0 ? 'Estimated Refund' : 'Net Balance Due'} Breakdown ({taxYear})
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        askTaxAdvisor(
                          est.net_balance_due_minor < -500_000
                            ? `I am projected to receive a ${taxYear} tax refund over $5,000. How should I tune my W-4 withholding to unlock monthly take-home cashflow without triggering safe harbor penalties?`
                            : `Review my ${taxYear} Federal vs ${estStateCode} balance due/refund and safe-harbor gap.`,
                        )
                      }
                      className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                      style={{
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {est.net_balance_due_minor < -500_000 ? 'Ask Advisor how to tune W-4 →' : 'Ask Advisor →'}
                    </button>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Federal Balance</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.fed_liability_minor - est.projected_fed_withheld_minor} signed showCents={false} /></div>
                    </div>
                    {hasStateTax && (
                      <div>
                        <div style={{ color: 'var(--text-muted)' }}>{estStateCode} Balance</div>
                        <div className="font-semibold"><SensitiveValue kind="money" amountMinor={(est.state_liability_minor ?? est.ca_liability_minor) - (est.projected_state_withheld_minor ?? est.projected_ca_withheld_minor)} signed showCents={false} /></div>
                      </div>
                    )}
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Combined Net</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.net_balance_due_minor} signed showCents={false} /></div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--text-muted)' }}>Safe Harbor Gap</div>
                      <div className="font-semibold"><SensitiveValue kind="money" amountMinor={est.safe_harbor_gap_minor} showCents={false} /></div>
                    </div>
                  </div>
                  {est.net_balance_due_minor < -500_000 && (
                    <div className="text-[11px]" style={{ color: 'var(--fin-gain)' }}>
                      Withholding efficiency tip: tuning your W-4 could unlock ~
                      <SensitiveValue kind="money" amountMinor={Math.round(Math.abs(est.net_balance_due_minor) / 12)} showCents={false} />
                      /mo in take-home pay while staying above safe harbor.
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          <TaxIntelligencePanel
            est={est}
            taxYear={taxYear}
            scope={filingStatus === 'single' ? 'individual' : 'household'}
            onNavigate={onNavigate}
          />

          {/* Income & YTD Sources Breakdown */}
          {est.income_breakdown && (() => {
            const bd = est.income_breakdown;
            return (
              <section
                data-testid="tax-income-breakdown"
                className="rounded-[14px] border p-5 space-y-3"
                style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
              >
                <div>
                  <h3 className="text-sm font-semibold">
                    Income &amp; YTD Sources Used for {taxYear} Taxes
                  </h3>
                  <p className="text-xs mt-0.5" style={{ color: 'var(--text-muted)' }}>
                    {bd.selection_rule}
                  </p>
                </div>

                {bd.included_paystubs.length > 0 && (
                  <div className="space-y-2">
                    {bd.included_paystubs.map((s) => (
                      <div
                        key={s.id}
                        data-testid={`breakdown-included-${s.id}`}
                        className="rounded-xl border p-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs"
                        style={{
                          borderColor: 'var(--border-subtle)',
                          backgroundColor: 'var(--bg-surface-subtle)',
                        }}
                      >
                        <div className="space-y-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                              style={{
                                backgroundColor: 'var(--status-fresh-bg)',
                                color: 'var(--status-fresh)',
                              }}
                            >
                              Included
                            </span>
                            <span className="font-semibold truncate">
                              {s.partner_name} · {s.employer_name ?? s.source_type}
                            </span>
                            <span
                              className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              {s.annualization_mode === 'as_is'
                                ? 'Full-Year'
                                : `Annualized (${s.periods_elapsed}/${s.pay_periods_per_year})`}
                            </span>
                          </div>
                          <div style={{ color: 'var(--text-muted)' }}>
                            Pay date {s.pay_date} · Fed withheld{' '}
                            <SensitiveValue
                              kind="money"
                              amountMinor={s.counted_fed_withheld_minor}
                              showCents={false}
                            />
                            {hasStateTax && (
                              <>
                                {' '}· {estStateCode} withheld{' '}
                                <SensitiveValue
                                  kind="money"
                                  amountMinor={s.counted_state_withheld_minor}
                                  showCents={false}
                                />
                              </>
                            )}
                          </div>
                        </div>

                        <div className="sm:text-right shrink-0 tabular-nums">
                          <div className="font-semibold text-sm">
                            <SensitiveValue
                              kind="money"
                              amountMinor={s.counted_gross_minor}
                              showCents={false}
                            />
                          </div>
                          {s.annualization_mode === 'annualized' && (
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                              YTD:{' '}
                              <SensitiveValue
                                kind="money"
                                amountMinor={s.ytd_gross_minor}
                                showCents={false}
                              />
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {bd.other_income_minor > 0 && (
                  <div
                    className="rounded-xl border px-3 py-2 flex items-center justify-between text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <span className="font-medium" style={{ color: 'var(--text-secondary)' }}>
                      Other Income (Profile)
                    </span>
                    <span className="font-semibold tabular-nums">
                      <SensitiveValue
                        kind="money"
                        amountMinor={bd.other_income_minor}
                        showCents={false}
                      />
                    </span>
                  </div>
                )}

                <div
                  className="pt-2 border-t flex flex-wrap items-center justify-between gap-2 text-xs"
                  style={{ borderColor: 'var(--border-subtle)' }}
                >
                  <div style={{ color: 'var(--text-secondary)' }}>
                    Total Gross{' '}
                    <strong className="tabular-nums" style={{ color: 'var(--text-primary)' }}>
                      <SensitiveValue
                        kind="money"
                        amountMinor={bd.total_gross_minor}
                        showCents={false}
                      />
                    </strong>
                    {' · '}AGI{' '}
                    <strong className="tabular-nums" style={{ color: 'var(--text-primary)' }}>
                      <SensitiveValue kind="money" amountMinor={est.agi_minor} showCents={false} />
                    </strong>
                  </div>
                  {bd.fed_deduction_minor > 0 && (
                    <div style={{ color: 'var(--text-muted)' }}>
                      {bd.fed_deduction_type === 'itemized' ? 'Itemized' : 'Standard'} deduction:{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={bd.fed_deduction_minor}
                        showCents={false}
                      />
                    </div>
                  )}
                </div>

                {bd.superseded_paystubs.length > 0 && (
                  <div
                    className="pt-2 border-t space-y-2"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>
                      Excluded / Superseded ({bd.superseded_paystubs.length})
                    </div>
                    <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                      Older YTD snapshots for the same partner are excluded so income is not double-counted.
                    </p>
                    {bd.superseded_paystubs.map((s) => (
                      <div
                        key={s.id}
                        data-testid={`breakdown-superseded-${s.id}`}
                        className="rounded-lg border px-3 py-2 flex items-center justify-between gap-2 text-xs"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      >
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                              style={{
                                backgroundColor: 'var(--status-stale-bg)',
                                color: 'var(--status-stale)',
                              }}
                            >
                              Superseded
                            </span>
                            <span className="font-medium truncate">
                              {s.partner_name} · {s.employer_name ?? 'Paystub'}
                            </span>
                          </div>
                          <div className="text-[11px] mt-0.5" style={{ color: 'var(--text-muted)' }}>
                            {s.pay_date} · YTD Gross{' '}
                            <SensitiveValue
                              kind="money"
                              amountMinor={s.ytd_gross_minor}
                              showCents={false}
                            />
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => deletePaystub.mutate(s.id)}
                          aria-label={`Delete superseded paystub ${s.pay_date}`}
                          className="p-1 cursor-pointer shrink-0"
                          style={{ color: 'var(--status-error)' }}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            );
          })()}

          {/* Q1-Q4 Schedule */}
          <section
            className="rounded-[14px] border p-5 space-y-3"
            style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">
                Quarterly Estimated Payments ({hasStateTax ? `IRS & ${estStateAgency}` : isNonUs ? 'N/A' : 'IRS'})
              </h3>
              {(est.federal_safe_harbor || est.state_safe_harbor) && (
                <div className="flex flex-wrap items-center gap-2 text-[11px]" data-testid="safe-harbor-split-pills">
                  {est.federal_safe_harbor && (
                    <span
                      className="rounded-full border px-2.5 py-0.5"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      IRS Safe Harbor:{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={est.federal_safe_harbor.target_minor}
                        showCents={false}
                      />{' '}
                      (gap{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={est.federal_safe_harbor.gap_minor}
                        showCents={false}
                      />
                      )
                    </span>
                  )}
                  {est.state_safe_harbor && hasStateTax && (
                    <span
                      className="rounded-full border px-2.5 py-0.5"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {estStateAgency} Safe Harbor:{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={est.state_safe_harbor.target_minor}
                        showCents={false}
                      />{' '}
                      (gap{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={est.state_safe_harbor.gap_minor}
                        showCents={false}
                      />
                      )
                    </span>
                  )}
                </div>
              )}
            </div>
            {est.state_safe_harbor?.ca_high_income_disallowed && (
              <div
                className="rounded-lg border px-3 py-2 text-xs"
                data-testid="ca-high-income-safe-harbor-notice"
                style={{
                  borderColor: 'rgba(245, 158, 11, 0.35)',
                  backgroundColor: 'rgba(245, 158, 11, 0.08)',
                  color: 'var(--text-primary)',
                }}
              >
                California $1M+ AGI rule: prior-year 110% safe harbor is disallowed — 90% of current-year CA tax is required to avoid underpayment penalties.
              </div>
            )}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {est.quarterly_schedule.map((q) => (
                <div
                  key={q.quarter}
                  className="rounded-xl border p-3 text-xs"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="font-semibold">
                    {q.quarter} · Due {q.due_date}
                  </div>
                  <div className="text-base font-semibold mt-1">
                    <SensitiveValue
                      kind="money"
                      amountMinor={q.recommended_payment_minor}
                      showCents={false}
                    />
                  </div>
                  {(q.fed_recommended_minor !== undefined || q.state_recommended_minor !== undefined) && (
                    <div
                      className="mt-1 flex items-center justify-between text-[11px]"
                      style={{ color: 'var(--text-secondary)' }}
                    >
                      <span>
                        Fed{' '}
                        <SensitiveValue
                          kind="money"
                          amountMinor={q.fed_recommended_minor ?? 0}
                          showCents={false}
                        />
                      </span>
                      {hasStateTax && (
                        <span>
                          {estStateAgency}{' '}
                          <SensitiveValue
                            kind="money"
                            amountMinor={q.state_recommended_minor ?? 0}
                            showCents={false}
                          />
                        </span>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </>
      )}

      {/* Paystub / W-2 Ingestion + Tax Profile */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <h3 className="text-sm font-semibold">Ingest Paystub / W-2 (PDF or Manual YTD)</h3>
          <form onSubmit={handleIngestPaystub} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Partner</label>
                <select
                  value={partnerId || householdQuery.data?.members[0]?.id || ''}
                  onChange={(e) => setPartnerId(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  {(householdQuery.data?.members ?? []).map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.display_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Pay Date</label>
                <DatePicker
                  value={payDate}
                  onChange={setPayDate}
                  ariaLabel="Pay Date"
                  required
                  className="w-full"
                />
              </div>
            </div>

            <FileDropzone
              accept=".pdf"
              selectedFile={pdfFile}
              disabled={scanningPdf}
              testId="paystub-pdf-dropzone"
              label={
                scanningPdf
                  ? 'Scanning PDF with pdfplumber...'
                  : 'Drag & drop Paystub / W-2 PDF (Workday / Google UKG / ADP / Gusto), or click to browse'
              }
              hint="Max 10 MB · Parsed 100% locally"
              onFileSelect={(file) => {
                void handlePreviewPdf(file);
              }}
            />

            {pdfPreview && (
              <div
                data-testid="paystub-extracted-panel"
                className="rounded-xl border p-3 space-y-2 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold" style={{ color: 'var(--fin-gain)' }}>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Extracted from PDF ({pdfPreview.extracted_fields.length} field(s) · {pdfPreview.raw_line_count} lines scanned)
                  </span>
                </div>
                {pdfPreview.matched_lines.length > 0 ? (
                  <div className="space-y-1 max-h-32 overflow-y-auto">
                    {pdfPreview.matched_lines.map((m, i) => (
                      <div
                        key={i}
                        className="flex items-center justify-between gap-2 rounded px-2 py-1"
                        style={{ backgroundColor: 'var(--bg-surface)' }}
                      >
                        <span className="font-medium truncate">{m.label}</span>
                        <span className="tabular-nums font-semibold">
                          <SensitiveValue kind="money" amountMinor={m.value_minor} />
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ color: 'var(--status-stale)' }}>
                    No standard YTD rows matched automatically — please enter values below.
                  </div>
                )}
                {pdfPreview.warnings.length > 0 && (
                  <ul className="list-disc pl-4" style={{ color: 'var(--status-stale)' }}>
                    {pdfPreview.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                )}

                {pdfPreview.breakdown && (
                  <div
                    data-testid="paystub-itemized-breakdown"
                    className="pt-2 border-t space-y-2"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="flex flex-wrap gap-2 text-[11px]">
                      {pdfPreview.is_full_year_summary && (
                        <span
                          className="rounded-full px-2 py-0.5 font-semibold"
                          style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                        >
                          Full-Year Summary ({pdfPreview.tax_year ?? ''})
                        </span>
                      )}
                      {(pdfPreview.ytd_employer_401k_match_minor ?? 0) > 0 && (
                        <span className="rounded-full px-2 py-0.5 font-medium" style={{ backgroundColor: 'var(--bg-surface)' }}>
                          ER 401(k) Match: <SensitiveValue kind="money" amountMinor={pdfPreview.ytd_employer_401k_match_minor ?? 0} showCents={false} />
                        </span>
                      )}
                      {(pdfPreview.ytd_aftertax_401k_minor ?? 0) > 0 && (
                        <span className="rounded-full px-2 py-0.5 font-medium" style={{ backgroundColor: 'var(--bg-surface)' }}>
                          After-Tax 401(k) (Mega Backdoor):{' '}
                          <SensitiveValue kind="money" amountMinor={pdfPreview.ytd_aftertax_401k_minor ?? 0} showCents={false} />
                        </span>
                      )}
                      {(pdfPreview.ytd_pretax_health_fsa_minor ?? 0) > 0 && (
                        <span className="rounded-full px-2 py-0.5 font-medium" style={{ backgroundColor: 'var(--bg-surface)' }}>
                          Sec 125 Health/FSA: <SensitiveValue kind="money" amountMinor={pdfPreview.ytd_pretax_health_fsa_minor ?? 0} showCents={false} />
                        </span>
                      )}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px]">
                      {pdfPreview.breakdown.earnings_items.length > 0 && (
                        <div className="rounded border p-2 space-y-1" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
                          <div className="font-semibold">Earnings ({pdfPreview.breakdown.earnings_items.length})</div>
                          {pdfPreview.breakdown.earnings_items.slice(0, 6).map((it, idx) => (
                            <div key={idx} className="flex justify-between gap-1">
                              <span className="truncate">{it.label}</span>
                              <span className="tabular-nums font-medium"><SensitiveValue kind="money" amountMinor={it.amount_minor} showCents={false} /></span>
                            </div>
                          ))}
                        </div>
                      )}
                      {pdfPreview.breakdown.deduction_items.length > 0 && (
                        <div className="rounded border p-2 space-y-1" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
                          <div className="font-semibold">Deductions EE/ER ({pdfPreview.breakdown.deduction_items.length})</div>
                          {pdfPreview.breakdown.deduction_items.slice(0, 6).map((it, idx) => (
                            <div key={idx} className="flex justify-between gap-1">
                              <span className="truncate">{it.label}</span>
                              <span className="tabular-nums font-medium"><SensitiveValue kind="money" amountMinor={it.employee_minor} showCents={false} /></span>
                            </div>
                          ))}
                        </div>
                      )}
                      {pdfPreview.breakdown.tax_items.length > 0 && (
                        <div className="rounded border p-2 space-y-1" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
                          <div className="font-semibold">Taxes ({pdfPreview.breakdown.tax_items.length})</div>
                          {pdfPreview.breakdown.tax_items.slice(0, 6).map((it, idx) => (
                            <div key={idx} className="flex justify-between gap-1">
                              <span className="truncate">{it.label}</span>
                              <span className="tabular-nums font-medium"><SensitiveValue kind="money" amountMinor={it.amount_minor} showCents={false} /></span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <TextInput
                compact
                placeholder="Employer"
                value={employer}
                onChange={(e) => setEmployer(e.target.value)}
              />
              <CurrencyInput
                compact
                placeholder="YTD Gross"
                value={ytdGross}
                onValueChange={setYtdGross}
              />
              <CurrencyInput
                compact
                placeholder="YTD Fed Withheld"
                value={ytdFed}
                onValueChange={setYtdFed}
              />
              <CurrencyInput
                compact
                placeholder={`YTD ${activeStateOpt.code !== 'NONE' ? activeStateOpt.code : 'State'} Withheld`}
                value={ytdCa}
                onValueChange={setYtdCa}
              />
              <CurrencyInput
                compact
                placeholder="YTD 401(k)"
                value={ytd401k}
                onValueChange={setYtd401k}
              />
              <CurrencyInput
                compact
                placeholder="YTD HSA"
                value={ytdHsa}
                onValueChange={setYtdHsa}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <NumberInput
                label="Periods / Year"
                min={1}
                max={52}
                value={periodsPerYear}
                onChange={(e) => setPeriodsPerYear(e.target.value)}
                onClearZero={setPeriodsPerYear}
              />
              <NumberInput
                label="Periods Elapsed"
                min={1}
                max={52}
                value={periodsElapsed}
                onChange={(e) => setPeriodsElapsed(e.target.value)}
                onClearZero={setPeriodsElapsed}
              />
            </div>

            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm" data-testid="ingest-paystub-btn">
                Ingest Paystub
              </Button>
            </div>
          </form>

          {(paystubsQuery.data?.paystubs.length ?? 0) > 0 && (
            <div className="pt-2 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
              <div className="text-xs font-semibold">Ingested Paystubs</div>
              {paystubsQuery.data?.paystubs.map((p) => {
                const isIncluded = !!est?.income_breakdown?.included_paystubs.some(
                  (x) => x.id === p.id,
                );
                const isSuperseded = !!est?.income_breakdown?.superseded_paystubs.some(
                  (x) => x.id === p.id,
                );
                const stubYear = p.tax_year ?? Number(p.pay_date.slice(0, 4));
                return (
                  <div
                    key={p.id}
                    data-testid={`ingested-paystub-${p.id}`}
                    className="flex items-center justify-between text-xs rounded-lg border p-2.5 gap-2"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5 font-medium">
                        <span>
                          {p.partner_name ?? 'Partner'} · {p.employer_name ?? p.source_type}
                        </span>
                        {isIncluded ? (
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                            style={{
                              backgroundColor: 'var(--status-fresh-bg)',
                              color: 'var(--status-fresh)',
                            }}
                          >
                            Included in {taxYear}
                          </span>
                        ) : isSuperseded ? (
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                            style={{
                              backgroundColor: 'var(--status-stale-bg)',
                              color: 'var(--status-stale)',
                            }}
                          >
                            Superseded
                          </span>
                        ) : stubYear !== taxYear ? (
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                            style={{
                              backgroundColor: 'var(--bg-surface-subtle)',
                              color: 'var(--text-muted)',
                            }}
                          >
                            {stubYear} Tax Year
                          </span>
                        ) : null}
                      </div>
                      <div style={{ color: 'var(--text-muted)' }}>
                        {p.pay_date} · Gross{' '}
                        <SensitiveValue kind="money" amountMinor={p.ytd_gross_minor} showCents={false} />
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => deletePaystub.mutate(p.id)}
                      aria-label="Delete paystub"
                      className="p-1 cursor-pointer shrink-0"
                      style={{ color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <h3 className="text-sm font-semibold">
            Tax Profile &amp; Safe-Harbor Inputs ({findFilingStatusOption(filingStatus, filingStatusOptions).short_label} · {findTaxStateOption(taxState, taxStateOptions).code})
          </h3>
          <form onSubmit={handleSaveProfile} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Filing Status</label>
                <select
                  aria-label="Tax Filing Status"
                  data-testid="tax-filing-status-select"
                  value={filingStatus}
                  onChange={(e) => setFilingStatus(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  {filingStatusOptions.map((fs) => (
                    <option key={fs.code} value={fs.code}>
                      {fs.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Tax State / Jurisdiction</label>
                <select
                  aria-label="Tax State"
                  data-testid="tax-state-select"
                  value={taxState}
                  onChange={(e) => setTaxState(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  {taxStateOptions.map((st) => (
                    <option key={st.code} value={st.code}>
                      {st.code === 'NONE' ? st.name : `${st.name} (${st.code})`}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <CurrencyInput
              label="Other Income (1099 / RSU / Interest / Cap Gains)"
              placeholder="0"
              value={otherIncome}
              onValueChange={setOtherIncome}
            />
            <CurrencyInput
              label="Itemized Deductions (0 = Standard Deduction)"
              placeholder="0"
              value={itemizedDed}
              onValueChange={setItemizedDed}
            />
            {est?.prior_year_source === 'filed_return' && (
              <div className="flex items-center justify-between pt-1">
                <span className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  Prior-Year Tax Baseline
                </span>
                <span
                  className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                  data-testid="prior-year-auto-linked-pill"
                  style={{
                    backgroundColor: 'rgba(16, 185, 129, 0.12)',
                    color: 'var(--fin-gain)',
                  }}
                >
                  Auto-linked from Filed Return
                </span>
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <CurrencyInput
                label="Prior-Year Fed Tax"
                placeholder="0"
                value={priorFed}
                onValueChange={setPriorFed}
              />
              <CurrencyInput
                label={`Prior-Year ${taxState !== 'NONE' ? taxState : 'State'} Tax`}
                placeholder="0"
                value={priorCa}
                onValueChange={setPriorCa}
              />
            </div>
            <CurrencyInput
              label="Quarterly Estimated Payments Already Made"
              placeholder="0"
              value={quarterlyPaid}
              onValueChange={setQuarterlyPaid}
            />

            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <button
                type="button"
                className="flex w-full items-center justify-between text-left text-xs font-semibold"
                data-testid="toggle-structured-tax-fields"
                onClick={() => setShowStructuredFields((prev) => !prev)}
              >
                <span>Investment Income &amp; Schedule A Deductions</span>
                {showStructuredFields ? (
                  <ChevronDown className="h-4 w-4" style={{ color: 'var(--text-muted)' }} />
                ) : (
                  <ChevronRight className="h-4 w-4" style={{ color: 'var(--text-muted)' }} />
                )}
              </button>
              {showStructuredFields && (
                <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <CurrencyInput
                    label="Qualified Dividends"
                    placeholder="0"
                    value={qualifiedDividends}
                    onValueChange={setQualifiedDividends}
                  />
                  <CurrencyInput
                    label="Capital Loss Carryover"
                    placeholder="0"
                    value={capitalLossCarryover}
                    onValueChange={setCapitalLossCarryover}
                  />
                  <CurrencyInput
                    label="Short-Term Capital Gains"
                    placeholder="0"
                    value={stcg}
                    onValueChange={setStcg}
                  />
                  <CurrencyInput
                    label="Long-Term Capital Gains"
                    placeholder="0"
                    value={ltcg}
                    onValueChange={setLtcg}
                  />
                  <CurrencyInput
                    label="Interest Income"
                    placeholder="0"
                    value={interestIncome}
                    onValueChange={setInterestIncome}
                  />
                  <CurrencyInput
                    label="Mortgage Interest (Sch. A)"
                    placeholder="0"
                    value={mortgageInterest}
                    onValueChange={setMortgageInterest}
                  />
                  <CurrencyInput
                    label="Property Tax (SALT / Sch. A)"
                    placeholder="0"
                    value={propertyTax}
                    onValueChange={setPropertyTax}
                  />
                  <CurrencyInput
                    label="Charitable Contributions (Sch. A)"
                    placeholder="0"
                    value={charitableContributions}
                    onValueChange={setCharitableContributions}
                  />
                </div>
              )}
            </div>
            <div className="flex justify-end pt-2">
              <Button type="submit" variant="primary" size="sm" loading={saveProfile.isPending}>
                Save Tax Profile
              </Button>
            </div>
          </form>
        </section>
      </div>
      <DocumentPreviewModal
        documentId={previewDoc?.id ?? null}
        initialPage={previewDoc?.page ?? 1}
        onClose={() => setPreviewDoc(null)}
      />
    </div>
  );
}
