import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Link2, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  CreditSummaryResponseSchema,
  type CreditBureau,
  type CreditReportAccount,
  type CreditScoreRecord,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { InfoTooltip } from '../../components/ui/InfoTooltip';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { formatBpsPercent, parseAmountToMinor } from '../../lib/money';

const BUREAUS: { id: CreditBureau; label: string }[] = [
  { id: 'experian', label: 'Experian' },
  { id: 'equifax', label: 'Equifax' },
  { id: 'transunion', label: 'TransUnion' },
];

function getScoreTier(score: number, model?: string): { label: string; color: string; bg: string } {
  const isVantage = Boolean(model?.toLowerCase().includes('vantage'));
  if (isVantage) {
    if (score >= 781) {
      return { label: 'Excellent', color: 'var(--fin-gain)', bg: 'var(--fin-gain-bg)' };
    }
    if (score >= 661) {
      return { label: 'Good', color: 'var(--brand-primary)', bg: 'var(--brand-subtle)' };
    }
    if (score >= 601) {
      return { label: 'Fair', color: 'var(--status-stale)', bg: 'var(--status-stale-bg)' };
    }
    return { label: 'Poor', color: 'var(--status-error)', bg: 'var(--status-error-bg)' };
  }
  if (score >= 800) {
    return { label: 'Exceptional', color: 'var(--fin-gain)', bg: 'var(--fin-gain-bg)' };
  }
  if (score >= 740) {
    return { label: 'Very Good', color: 'var(--fin-gain)', bg: 'var(--fin-gain-bg)' };
  }
  if (score >= 670) {
    return { label: 'Good', color: 'var(--brand-primary)', bg: 'var(--brand-subtle)' };
  }
  if (score >= 580) {
    return { label: 'Fair', color: 'var(--status-stale)', bg: 'var(--status-stale-bg)' };
  }
  return { label: 'Poor', color: 'var(--status-error)', bg: 'var(--status-error-bg)' };
}

function getLatestScoreByBureau(
  bureau: CreditBureau,
  latestScores?: Record<string, CreditScoreRecord | null>,
  scores?: CreditScoreRecord[],
): CreditScoreRecord | null {
  const fromMap = latestScores?.[bureau];
  if (fromMap) return fromMap;
  const matching = (scores ?? []).filter((s) => s.bureau === bureau);
  if (matching.length === 0) return null;
  return matching.sort((a, b) => b.as_of_date.localeCompare(a.as_of_date))[0] ?? null;
}

export function CreditPage() {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();

  const [scoreFormOpen, setScoreFormOpen] = useState(false);
  const [tradelineFormOpen, setTradelineFormOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Log Bureau Score state
  const [bureau, setBureau] = useState<CreditBureau>('experian');
  const [scoreStr, setScoreStr] = useState('');
  const [scoreModel, setScoreModel] = useState('FICO Score 8');
  const [asOfDate, setAsOfDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [utilPctStr, setUtilPctStr] = useState('');
  const [onTimePctStr, setOnTimePctStr] = useState('100.0');
  const [derogStr, setDerogStr] = useState('0');
  const [inquiriesStr, setInquiriesStr] = useState('');

  // Add Tradeline state
  const [tlBureau, setTlBureau] = useState<CreditBureau>('experian');
  const [creditorName, setCreditorName] = useState('');
  const [accountType, setAccountType] = useState('credit_card');
  const [last4, setLast4] = useState('');
  const [balanceStr, setBalanceStr] = useState('');
  const [limitStr, setLimitStr] = useState('');

  // Per-tradeline selected link account id
  const [linkTargetById, setLinkTargetById] = useState<Record<string, string>>({});

  const creditQuery = useQuery({
    queryKey: ['credit', 'summary', scope],
    queryFn: () =>
      apiRequest(`/api/v1/credit/summary?scope=${scope}`, {
        schema: CreditSummaryResponseSchema,
      }),
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, {
        schema: AccountsListResponseSchema,
      }),
  });

  const invalidateCreditAndFinance = () => {
    void queryClient.invalidateQueries({ queryKey: ['credit'] });
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
    void queryClient.invalidateQueries({ queryKey: ['checklist'] });
  };

  const logScoreMutation = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/credit/scores', { method: 'POST', body }),
    onSuccess: () => {
      setScoreFormOpen(false);
      setError(null);
      invalidateCreditAndFinance();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to log credit score.'),
  });

  const addTradelineMutation = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/credit/accounts', { method: 'POST', body }),
    onSuccess: () => {
      setTradelineFormOpen(false);
      setCreditorName('');
      setLast4('');
      setBalanceStr('');
      setLimitStr('');
      setError(null);
      invalidateCreditAndFinance();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to add credit account.'),
  });

  const linkAccountMutation = useMutation({
    mutationFn: ({ tradelineId, accountId }: { tradelineId: string; accountId: string }) =>
      apiRequest(`/api/v1/credit/accounts/${encodeURIComponent(tradelineId)}/link`, {
        method: 'POST',
        body: { account_id: accountId },
      }),
    onSuccess: () => {
      setError(null);
      invalidateCreditAndFinance();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to link account.'),
  });

  const createAccountMutation = useMutation({
    mutationFn: (tradelineId: string) =>
      apiRequest(`/api/v1/credit/accounts/${encodeURIComponent(tradelineId)}/create-account`, {
        method: 'POST',
      }),
    onSuccess: () => {
      setError(null);
      invalidateCreditAndFinance();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create linked account.'),
  });

  const dismissTradelineMutation = useMutation({
    mutationFn: (tradelineId: string) =>
      apiRequest(`/api/v1/credit/accounts/${encodeURIComponent(tradelineId)}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      setError(null);
      invalidateCreditAndFinance();
    },
  });

  const handleLogScore = (e: FormEvent) => {
    e.preventDefault();
    const score = Math.round(Number(scoreStr));
    if (!Number.isFinite(score) || score < 300 || score > 850) {
      setError('Enter a valid credit score between 300 and 850.');
      return;
    }
    const utilBps = Math.max(0, Math.min(10000, Math.round(Number(utilPctStr || 0) * 100)));
    const onTimeBps = Math.max(0, Math.min(10000, Math.round(Number(onTimePctStr || 100) * 100)));
    logScoreMutation.mutate({
      bureau,
      score,
      score_model: scoreModel.trim() || 'FICO Score 8',
      as_of_date: asOfDate,
      utilization_bps: Number.isFinite(utilBps) ? utilBps : 0,
      on_time_payment_bps: Number.isFinite(onTimeBps) ? onTimeBps : 10000,
      derogatory_marks: Math.max(0, Math.round(Number(derogStr || 0)) || 0),
      hard_inquiries: Math.max(0, Math.round(Number(inquiriesStr || 0)) || 0),
    });
  };

  const handleAddTradeline = (e: FormEvent) => {
    e.preventDefault();
    if (!creditorName.trim()) {
      setError('Creditor name is required.');
      return;
    }
    const reportedBalanceMinor = parseAmountToMinor(balanceStr || '0', 'USD') ?? 0;
    const creditLimitMinor = parseAmountToMinor(limitStr || '0', 'USD') ?? 0;
    addTradelineMutation.mutate({
      bureau: tlBureau,
      creditor_name: creditorName.trim(),
      account_type: accountType,
      last4: last4.trim() || null,
      reported_balance_minor: reportedBalanceMinor,
      credit_limit_minor: creditLimitMinor,
      status: 'open',
    });
  };

  const data = creditQuery.data;
  const scopedAccounts = accountsQuery.data?.accounts ?? [];
  const tradelines: CreditReportAccount[] = (
    data?.accounts?.length ? data.accounts : data?.tradelines ?? []
  ).filter((t) => !t.dismissed_as_duplicate);
  const compositeScore = data?.composite_score ?? null;
  const unlinkedCount =
    data?.unlinked_count ?? tradelines.filter((t) => !t.linked_account_id).length;

  return (
    <div className="space-y-5" data-testid="credit-page">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="h-5 w-5" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-semibold">Multi-Bureau Credit Rating</h2>
              {compositeScore != null && (
                <span className="inline-flex items-center gap-1">
                  <span
                    data-testid="credit-composite-score"
                    className="rounded-full px-2.5 py-0.5 text-xs font-semibold tabular-nums"
                    style={{
                      backgroundColor: getScoreTier(compositeScore, data?.scores?.[0]?.score_model).bg,
                      color: getScoreTier(compositeScore, data?.scores?.[0]?.score_model).color,
                    }}
                  >
                    Composite {compositeScore} ·{' '}
                    {getScoreTier(compositeScore, data?.scores?.[0]?.score_model).label}
                  </span>
                  <InfoTooltip
                    label="Composite credit score formula"
                    content="Equal-weighted average across your latest Experian, Equifax, and TransUnion scores."
                    align="left"
                    testId="credit-composite-info"
                  />
                </span>
              )}
            </div>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Track Experian, Equifax &amp; TransUnion scores and link reported tradelines to live Vault accounts
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            data-testid="toggle-log-score-btn"
            onClick={() => {
              setScoreFormOpen((v) => !v);
              setTradelineFormOpen(false);
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Log Bureau Score</span>
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            data-testid="toggle-add-tradeline-btn"
            onClick={() => {
              setTradelineFormOpen((v) => !v);
              setScoreFormOpen(false);
            }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Credit Report Account</span>
          </Button>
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

      {scoreFormOpen && (
        <form
          onSubmit={handleLogScore}
          data-testid="log-credit-score-form"
          className="rounded-[14px] border p-4 space-y-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <h3 className="text-sm font-semibold">Log Bureau Credit Score</h3>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <Select
              label="Bureau"
              value={bureau}
              onChange={(e) => setBureau(e.target.value as CreditBureau)}
            >
              {BUREAUS.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.label}
                </option>
              ))}
            </Select>
            <TextInput
              label="Score (300–850)"
              type="number"
              min={300}
              max={850}
              placeholder="785"
              value={scoreStr}
              onChange={(e) => setScoreStr(e.target.value)}
            />
            <TextInput
              label="Score Model"
              value={scoreModel}
              onChange={(e) => setScoreModel(e.target.value)}
            />
            <div>
              <label className="block text-xs font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                As Of Date
              </label>
              <DatePicker value={asOfDate} onChange={setAsOfDate} ariaLabel="Score As Of Date" />
            </div>
            <TextInput
              label="Utilization %"
              placeholder="4.0"
              value={utilPctStr}
              onChange={(e) => setUtilPctStr(e.target.value)}
            />
            <TextInput
              label="On-Time Payments %"
              value={onTimePctStr}
              onChange={(e) => setOnTimePctStr(e.target.value)}
            />
            <TextInput
              label="Derogatory Marks"
              type="number"
              min={0}
              value={derogStr}
              onChange={(e) => setDerogStr(e.target.value)}
            />
            <TextInput
              label="Hard Inquiries"
              type="number"
              min={0}
              placeholder="1"
              value={inquiriesStr}
              onChange={(e) => setInquiriesStr(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" size="sm" onClick={() => setScoreFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={logScoreMutation.isPending}>
              Save Score
            </Button>
          </div>
        </form>
      )}

      {tradelineFormOpen && (
        <form
          onSubmit={handleAddTradeline}
          data-testid="add-tradeline-form"
          className="rounded-[14px] border p-4 space-y-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <h3 className="text-sm font-semibold">Add Credit Report Account</h3>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Select
              label="Bureau"
              value={tlBureau}
              onChange={(e) => setTlBureau(e.target.value as CreditBureau)}
            >
              {BUREAUS.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.label}
                </option>
              ))}
            </Select>
            <TextInput
              label="Creditor Name"
              required
              placeholder="e.g. Chase Sapphire Reserve"
              value={creditorName}
              onChange={(e) => setCreditorName(e.target.value)}
            />
            <Select
              label="Account Type"
              value={accountType}
              onChange={(e) => setAccountType(e.target.value)}
            >
              <option value="credit_card">Credit Card</option>
              <option value="mortgage">Mortgage</option>
              <option value="auto_loan">Auto Loan</option>
              <option value="student_loan">Student Loan</option>
              <option value="personal_loan">Personal Loan</option>
              <option value="heloc">HELOC</option>
            </Select>
            <TextInput
              label="Last 4 Digits"
              maxLength={4}
              placeholder="1234"
              value={last4}
              onChange={(e) => setLast4(e.target.value)}
            />
            <CurrencyInput
              label="Reported Balance"
              value={balanceStr}
              onValueChange={setBalanceStr}
              placeholder="0.00"
            />
            <CurrencyInput
              label="Credit Limit"
              value={limitStr}
              onValueChange={setLimitStr}
              placeholder="0.00"
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" size="sm" onClick={() => setTradelineFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={addTradelineMutation.isPending}>
              Add Tradeline
            </Button>
          </div>
        </form>
      )}

      {/* 3-Bureau Score Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {BUREAUS.map((b) => {
          const rec = getLatestScoreByBureau(b.id, data?.latest_scores, data?.scores);
          const tier = rec ? getScoreTier(rec.score) : null;
          return (
            <section
              key={b.id}
              data-testid={`credit-bureau-card-${b.id}`}
              className="rounded-[14px] border p-4 space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
              }}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                    {b.label}
                  </div>
                  <div className="text-3xl font-bold tabular-nums mt-1">
                    {rec ? rec.score : '—'}
                  </div>
                </div>
                {tier && (
                  <span
                    className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                    style={{ backgroundColor: tier.bg, color: tier.color }}
                  >
                    {tier.label}
                  </span>
                )}
              </div>

              {rec ? (
                <div className="space-y-1.5 text-xs">
                  <div style={{ color: 'var(--text-secondary)' }}>
                    {rec.score_model} · As of {rec.as_of_date}
                  </div>
                  <div className="grid grid-cols-2 gap-2 pt-1 tabular-nums">
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>Utilization: </span>
                      <span className="font-semibold">{formatBpsPercent(rec.utilization_bps)}</span>
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>On-Time: </span>
                      <span className="font-semibold">{formatBpsPercent(rec.on_time_payment_bps)}</span>
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>Derogatory: </span>
                      <span className="font-semibold">{rec.derogatory_marks}</span>
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-muted)' }}>Inquiries: </span>
                      <span className="font-semibold">{rec.hard_inquiries}</span>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
                  No score logged for {b.label} yet.
                </p>
              )}
            </section>
          );
        })}
      </div>

      {/* Credit Reporting Accounts / Tradelines Table */}
      <section
        data-testid="credit-accounts-table"
        className="rounded-[14px] border p-5 space-y-3"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold">Credit Reporting Accounts &amp; Tradelines</h3>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Match reported credit accounts to existing Fin accounts or set up new liability accounts in 1 click
            </p>
          </div>
          {unlinkedCount > 0 && (
            <span
              data-testid="credit-unlinked-badge"
              className="rounded-full px-2.5 py-0.5 text-xs font-medium"
              style={{
                backgroundColor: 'var(--status-stale-bg)',
                color: 'var(--status-stale)',
              }}
            >
              {unlinkedCount} Unlinked Tradeline{unlinkedCount === 1 ? '' : 's'}
            </span>
          )}
        </div>

        {tradelines.length === 0 ? (
          <div
            className="rounded-xl border border-dashed p-6 text-center text-xs"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
          >
            No credit reporting accounts added yet. Click &ldquo;Add Credit Report Account&rdquo; to reconcile tradelines.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
                <tr>
                  <th className="text-left px-3 py-2 font-medium">Creditor</th>
                  <th className="text-left px-3 py-2 font-medium">Bureau</th>
                  <th className="text-right px-3 py-2 font-medium">Balance</th>
                  <th className="text-right px-3 py-2 font-medium">Limit</th>
                  <th className="text-left px-3 py-2 font-medium">Link Status</th>
                  <th className="text-right px-3 py-2 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {tradelines.map((t) => {
                  const isLinked = Boolean(t.linked_account_id);
                  const selectedAccountId =
                    linkTargetById[t.id] ?? t.suggested_account_id ?? scopedAccounts[0]?.id ?? '';
                  return (
                    <tr
                      key={t.id}
                      data-testid={`tradeline-row-${t.id}`}
                      className="border-t"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      <td className="px-3 py-2.5">
                        <div className="font-medium">{t.creditor_name}</div>
                        <div className="text-[11px] flex items-center gap-1.5" style={{ color: 'var(--text-muted)' }}>
                          <span className="capitalize">{t.account_type.replace('_', ' ')}</span>
                          {t.last4 && (
                            <>
                              <span>·</span>
                              <SensitiveValue kind="mask" maskLast4={t.last4} />
                            </>
                          )}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 capitalize" style={{ color: 'var(--text-secondary)' }}>
                        {t.bureau}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold">
                        <SensitiveValue kind="money" amountMinor={t.reported_balance_minor} showCents={false} />
                      </td>
                      <td className="px-3 py-2.5 text-right" style={{ color: 'var(--text-secondary)' }}>
                        {t.credit_limit_minor > 0 ? (
                          <SensitiveValue kind="money" amountMinor={t.credit_limit_minor} showCents={false} />
                        ) : (
                          '—'
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        {isLinked ? (
                          <span
                            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                            style={{
                              backgroundColor: 'var(--status-fresh-bg)',
                              color: 'var(--status-fresh)',
                            }}
                          >
                            <CheckCircle2 className="h-3 w-3" />
                            <span>
                              Linked ✓{t.linked_account_name ? ` (${t.linked_account_name})` : ''}
                            </span>
                          </span>
                        ) : (
                          <div className="space-y-0.5">
                            <span
                              className="inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium"
                              style={{
                                backgroundColor: 'var(--status-stale-bg)',
                                color: 'var(--status-stale)',
                              }}
                            >
                              Unlinked
                            </span>
                            {t.suggested_account_name && (
                              <div className="text-[11px]" style={{ color: 'var(--brand-primary)' }}>
                                Match: {t.suggested_account_name}
                              </div>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        {!isLinked && (
                          <div className="inline-flex items-center justify-end gap-1.5 flex-wrap">
                            {scopedAccounts.length > 0 && (
                              <>
                                <select
                                  aria-label={`Select account to link ${t.creditor_name}`}
                                  data-testid={`credit-link-select-${t.id}`}
                                  value={selectedAccountId}
                                  onChange={(e) =>
                                    setLinkTargetById((prev) => ({
                                      ...prev,
                                      [t.id]: e.target.value,
                                    }))
                                  }
                                  className="rounded-lg border px-2 py-1 text-xs bg-transparent"
                                  style={{ borderColor: 'var(--border-subtle)' }}
                                >
                                  {scopedAccounts.map((a) => (
                                    <option key={a.id} value={a.id}>
                                      {a.name}
                                    </option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  data-testid={`credit-link-acct-${t.id}`}
                                  disabled={!selectedAccountId || linkAccountMutation.isPending}
                                  onClick={() =>
                                    linkAccountMutation.mutate({
                                      tradelineId: t.id,
                                      accountId: selectedAccountId,
                                    })
                                  }
                                  className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                                  style={{
                                    borderColor: 'var(--border-subtle)',
                                    color: 'var(--text-primary)',
                                  }}
                                >
                                  <Link2 className="h-3 w-3" />
                                  <span>Link to Existing</span>
                                </button>
                              </>
                            )}
                            <button
                              type="button"
                              data-testid={`credit-create-acct-${t.id}`}
                              disabled={createAccountMutation.isPending}
                              onClick={() => createAccountMutation.mutate(t.id)}
                              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-white cursor-pointer"
                              style={{ backgroundColor: 'var(--brand-primary)' }}
                            >
                              <Plus className="h-3 w-3" />
                              <span>Setup New Account</span>
                            </button>
                            <button
                              type="button"
                              aria-label={`Dismiss ${t.creditor_name}`}
                              onClick={() => dismissTradelineMutation.mutate(t.id)}
                              className="p-1 rounded-lg cursor-pointer"
                              style={{ color: 'var(--status-error)' }}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
