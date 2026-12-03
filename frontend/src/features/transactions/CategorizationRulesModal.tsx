import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  ApplyRulesResponseSchema,
  CategorizationRuleDTOSchema,
  RulePreviewResponseSchema,
  type AccountDTO,
  type CategorizationRuleDTO,
  type CategoryDTO,
  type RulePreviewResponse,
} from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

export interface RuleSeedPreset {
  key: number;
  ruleName: string;
  matchField: 'merchant' | 'description' | 'any';
  matchOperator: 'contains' | 'equals' | 'prefix' | 'regex';
  matchValue: string;
  ruleAccountId: string;
  assignCategoryId: string;
  markAsTransfer: boolean;
}

interface CategorizationRulesModalProps {
  open: boolean;
  onClose: () => void;
  rules: CategorizationRuleDTO[];
  categories: CategoryDTO[];
  accounts: AccountDTO[];
  seedPreset: RuleSeedPreset | null;
  onLedgerChanged: () => void;
}

export function CategorizationRulesModal({
  open,
  onClose,
  rules,
  categories,
  accounts,
  seedPreset,
  onLedgerChanged,
}: CategorizationRulesModalProps) {
  const queryClient = useQueryClient();
  const [ruleName, setRuleName] = useState('');
  const [matchField, setMatchField] = useState<'merchant' | 'description' | 'any'>('merchant');
  const [matchOperator, setMatchOperator] = useState<'contains' | 'equals' | 'prefix' | 'regex'>('contains');
  const [matchValue, setMatchValue] = useState('');
  const [ruleAccountId, setRuleAccountId] = useState('');
  const [amountDirection, setAmountDirection] = useState<'' | 'inflow' | 'outflow'>('');
  const [hasSecondFilter, setHasSecondFilter] = useState(false);
  const [matchCombinator, setMatchCombinator] = useState<'AND' | 'OR'>('AND');
  const [matchField2, setMatchField2] = useState<'merchant' | 'description' | 'any'>('description');
  const [matchOperator2, setMatchOperator2] = useState<'contains' | 'equals' | 'prefix' | 'regex'>('contains');
  const [matchValue2, setMatchValue2] = useState('');
  const [assignCategoryId, setAssignCategoryId] = useState('');
  const [markAsTransfer, setMarkAsTransfer] = useState(false);
  const [stopProcessing, setStopProcessing] = useState(true);
  const [previewData, setPreviewData] = useState<RulePreviewResponse | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [ruleError, setRuleError] = useState<string | null>(null);
  const [ruleStatus, setRuleStatus] = useState<string | null>(null);

  useEffect(() => {
    if (!seedPreset) return;
    setRuleName(seedPreset.ruleName);
    setMatchField(seedPreset.matchField);
    setMatchOperator(seedPreset.matchOperator);
    setMatchValue(seedPreset.matchValue);
    setRuleAccountId(seedPreset.ruleAccountId);
    setAmountDirection('');
    setHasSecondFilter(false);
    setMatchValue2('');
    setAssignCategoryId(seedPreset.assignCategoryId);
    setMarkAsTransfer(seedPreset.markAsTransfer);
    setStopProcessing(true);
    setRuleError(null);
    setRuleStatus(null);
  }, [seedPreset]);

  const buildRuleConditionPayload = () => {
    const secondActive = hasSecondFilter && matchValue2.trim().length > 0;
    return {
      match_field: matchField,
      match_operator: matchOperator,
      match_value: matchValue,
      account_id: ruleAccountId || null,
      amount_direction: amountDirection || null,
      match_combinator: secondActive ? matchCombinator : 'AND',
      match_field_2: secondActive ? matchField2 : null,
      match_operator_2: secondActive ? matchOperator2 : null,
      match_value_2: secondActive ? matchValue2 : null,
      assign_category_id: assignCategoryId || null,
      mark_as_transfer: markAsTransfer,
    };
  };

  useEffect(() => {
    if (!open || !matchValue.trim() || (!assignCategoryId && !markAsTransfer)) {
      setPreviewData(null);
      setPreviewError(null);
      setPreviewLoading(false);
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    const timer = setTimeout(() => {
      void apiRequest('/api/v1/rules/preview', {
        method: 'POST',
        body: buildRuleConditionPayload(),
        schema: RulePreviewResponseSchema,
      })
        .then((res) => {
          if (!cancelled) {
            setPreviewData(res);
            setPreviewError(null);
          }
        })
        .catch((err) => {
          if (!cancelled) {
            setPreviewData(null);
            setPreviewError(err instanceof ApiError ? err.message : 'Invalid rule pattern.');
          }
        })
        .finally(() => {
          if (!cancelled) setPreviewLoading(false);
        });
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [
    open,
    matchField,
    matchOperator,
    matchValue,
    ruleAccountId,
    amountDirection,
    hasSecondFilter,
    matchCombinator,
    matchField2,
    matchOperator2,
    matchValue2,
    assignCategoryId,
    markAsTransfer,
  ]);

  const createRule = useMutation({
    mutationFn: async (body: unknown) => {
      const created = await apiRequest('/api/v1/rules', {
        method: 'POST',
        body,
        schema: CategorizationRuleDTOSchema,
      });
      const applied = await apiRequest('/api/v1/rules/apply', {
        method: 'POST',
        body: { dry_run: false, rule_id: created.id },
        schema: ApplyRulesResponseSchema,
      });
      return { created, applied };
    },
    onSuccess: ({ applied }) => {
      void queryClient.invalidateQueries({ queryKey: ['rules'] });
      onLedgerChanged();
      setRuleName('');
      setMatchValue('');
      setRuleAccountId('');
      setAmountDirection('');
      setHasSecondFilter(false);
      setMatchValue2('');
      setStopProcessing(true);
      setPreviewData(null);
      setRuleError(null);
      setRuleStatus(
        applied.updated_count > 0
          ? `Rule saved and applied to ${applied.updated_count} transaction(s).`
          : 'Rule saved.',
      );
    },
    onError: (err) => {
      setRuleError(err instanceof ApiError ? err.message : 'Failed to create rule.');
    },
  });

  const patchRule = useMutation({
    mutationFn: ({
      ruleId,
      body,
    }: {
      ruleId: string;
      body: { is_active?: boolean; stop_processing?: boolean; priority?: number };
    }) =>
      apiRequest(`/api/v1/rules/${encodeURIComponent(ruleId)}`, {
        method: 'PATCH',
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['rules'] });
    },
  });

  const reorderRules = useMutation({
    mutationFn: (ruleIds: string[]) =>
      apiRequest('/api/v1/rules/reorder', {
        method: 'PUT',
        body: { rule_ids: ruleIds },
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['rules'] });
    },
  });

  const deleteRule = useMutation({
    mutationFn: (ruleId: string) => apiRequest(`/api/v1/rules/${ruleId}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['rules'] });
    },
  });

  const applyRules = useMutation({
    mutationFn: (dryRun: boolean) =>
      apiRequest('/api/v1/rules/apply', {
        method: 'POST',
        body: { dry_run: dryRun },
        schema: ApplyRulesResponseSchema,
      }),
    onSuccess: (res) => {
      onLedgerChanged();
      setRuleStatus(
        res.dry_run
          ? `Dry run: ${res.updated_count} transaction(s) would be updated (${res.matched_count} matched).`
          : `Applied rules: updated ${res.updated_count} transaction(s).`,
      );
    },
  });

  const moveRule = (ruleId: string, direction: -1 | 1) => {
    const current = [...rules];
    const idx = current.findIndex((r) => r.id === ruleId);
    const swapIdx = idx + direction;
    if (idx < 0 || swapIdx < 0 || swapIdx >= current.length) return;
    const target = current[swapIdx]!;
    current[swapIdx] = current[idx]!;
    current[idx] = target;
    reorderRules.mutate(current.map((r) => r.id));
  };

  const formatRuleActionLabel = (rule: CategorizationRuleDTO): string => {
    const parts: string[] = [];
    if (rule.assign_category_id) {
      const catName =
        categories.find((c) => c.id === rule.assign_category_id)?.name ?? rule.assign_category_id;
      parts.push(`Set Category → ${catName}`);
    }
    if (rule.assign_merchant_name) {
      parts.push(`Rename Merchant → ${rule.assign_merchant_name}`);
    }
    if (rule.mark_as_transfer) {
      parts.push('Mark as Transfer');
    }
    return parts.length > 0 ? parts.join(' · ') : 'No action';
  };

  const handleCreateRule = (e: FormEvent) => {
    e.preventDefault();
    setRuleError(null);
    setRuleStatus(null);
    createRule.mutate({
      name: ruleName.trim(),
      stop_processing: stopProcessing,
      ...buildRuleConditionPayload(),
    });
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Categorization Rules"
    >
      <div
        className="w-full max-w-3xl max-h-[90vh] overflow-y-auto rounded-[14px] border p-6 space-y-5"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold">Categorization Rules</h2>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Ordered IF / THEN rules run top-to-bottom until a matching rule stops processing.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {ruleError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {ruleError}
          </div>
        )}
        {ruleStatus && (
          <div
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            {ruleStatus}
          </div>
        )}

        <form
          onSubmit={handleCreateRule}
          className="space-y-3 rounded-xl border p-4"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div className="text-xs font-semibold">Create Visual IF / THEN Rule</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <input
              type="text"
              required
              placeholder="Rule Name (e.g. Whole Foods)"
              value={ruleName}
              onChange={(e) => setRuleName(e.target.value)}
              className="rounded-lg border px-3 py-2 text-xs"
              style={{ borderColor: 'var(--border-strong)' }}
            />
            <div className="flex items-center gap-2">
              <span
                className="rounded px-2 py-1 text-[10px] font-bold uppercase tracking-wider shrink-0"
                style={{ backgroundColor: 'var(--fin-gain-bg)', color: 'var(--fin-gain)' }}
              >
                THEN
              </span>
              <select
                value={assignCategoryId}
                onChange={(e) => setAssignCategoryId(e.target.value)}
                className="flex-1 rounded-lg border px-3 py-2 text-xs"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <option value="">Select Category…</option>
                {categories.map((cat) => (
                  <option key={cat.id} value={cat.id}>
                    {cat.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div
            className="rounded-lg border p-3 space-y-2.5"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="flex items-center gap-2">
              <span
                className="rounded px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider"
                style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
              >
                IF
              </span>
              <span className="text-[11px] font-medium" style={{ color: 'var(--text-secondary)' }}>
                Transaction matches these conditions
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <select
                value={matchField}
                onChange={(e) =>
                  setMatchField(e.target.value as 'merchant' | 'description' | 'any')
                }
                className="rounded-lg border px-3 py-2 text-xs"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <option value="merchant">Merchant</option>
                <option value="description">Raw Description</option>
                <option value="any">Merchant or Description</option>
              </select>
              <select
                value={matchOperator}
                onChange={(e) =>
                  setMatchOperator(e.target.value as 'contains' | 'equals' | 'prefix' | 'regex')
                }
                className="rounded-lg border px-3 py-2 text-xs"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <option value="contains">Contains</option>
                <option value="prefix">Starts With</option>
                <option value="equals">Exact Match</option>
                <option value="regex">Regex (ReDoS-guarded)</option>
              </select>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <select
                data-testid="rule-account-select"
                value={ruleAccountId}
                onChange={(e) => setRuleAccountId(e.target.value)}
                className="rounded-lg border px-3 py-2 text-xs"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <option value="">All Accounts</option>
                {accounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {acc.name}
                    {acc.mask_last4 ? ` (••${acc.mask_last4})` : ''}
                  </option>
                ))}
              </select>
              <select
                data-testid="rule-direction-select"
                value={amountDirection}
                onChange={(e) =>
                  setAmountDirection(e.target.value as '' | 'inflow' | 'outflow')
                }
                className="rounded-lg border px-3 py-2 text-xs"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <option value="">Any Direction</option>
                <option value="outflow">Outflows only (-)</option>
                <option value="inflow">Inflows only (+)</option>
              </select>
            </div>
            <input
              type="text"
              required
              placeholder="Match pattern (e.g. WHOLEFDS)"
              value={matchValue}
              onChange={(e) => setMatchValue(e.target.value)}
              className="w-full rounded-lg border px-3 py-2 text-xs"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            />

            {!hasSecondFilter ? (
              <button
                type="button"
                onClick={() => setHasSecondFilter(true)}
                className="text-xs font-medium underline cursor-pointer self-start"
                style={{ color: 'var(--brand-primary)' }}
              >
                + Combine with 2nd filter (AND / OR)
              </button>
            ) : (
              <div
                className="flex flex-wrap gap-2 items-center rounded-lg border p-2.5"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              >
                <select
                  data-testid="rule-combinator-select"
                  value={matchCombinator}
                  onChange={(e) => setMatchCombinator(e.target.value as 'AND' | 'OR')}
                  className="rounded-lg border px-2 py-1.5 text-xs font-semibold"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                >
                  <option value="AND">AND</option>
                  <option value="OR">OR</option>
                </select>
                <select
                  data-testid="rule-field2-select"
                  value={matchField2}
                  onChange={(e) =>
                    setMatchField2(e.target.value as 'merchant' | 'description' | 'any')
                  }
                  className="rounded-lg border px-2 py-1.5 text-xs"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                >
                  <option value="merchant">Merchant</option>
                  <option value="description">Raw Description</option>
                  <option value="any">Merchant or Description</option>
                </select>
                <select
                  data-testid="rule-operator2-select"
                  value={matchOperator2}
                  onChange={(e) =>
                    setMatchOperator2(
                      e.target.value as 'contains' | 'equals' | 'prefix' | 'regex',
                    )
                  }
                  className="rounded-lg border px-2 py-1.5 text-xs"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                >
                  <option value="contains">Contains</option>
                  <option value="prefix">Starts With</option>
                  <option value="equals">Exact Match</option>
                  <option value="regex">Regex (ReDoS-guarded)</option>
                </select>
                <input
                  data-testid="rule-value2-input"
                  type="text"
                  placeholder="2nd match pattern"
                  value={matchValue2}
                  onChange={(e) => setMatchValue2(e.target.value)}
                  className="flex-1 min-w-[140px] rounded-lg border px-2.5 py-1.5 text-xs"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                />
                <button
                  type="button"
                  onClick={() => {
                    setHasSecondFilter(false);
                    setMatchValue2('');
                  }}
                  className="text-xs font-medium cursor-pointer px-2 py-1"
                  style={{ color: 'var(--status-error)' }}
                >
                  Remove
                </button>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={markAsTransfer}
                  onChange={(e) => setMarkAsTransfer(e.target.checked)}
                />
                <span>Mark as transfer</span>
              </label>
              <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  data-testid="rule-stop-processing-checkbox"
                  checked={stopProcessing}
                  onChange={(e) => setStopProcessing(e.target.checked)}
                />
                <span>Stop processing further rules</span>
              </label>
            </div>
            <button
              type="submit"
              disabled={createRule.isPending}
              className="rounded-lg px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-60 whitespace-nowrap"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              {previewData && previewData.would_update_count > 0
                ? `Save & Apply to ${previewData.would_update_count} Transactions`
                : 'Save Rule'}
            </button>
          </div>

          {(previewLoading || previewError || previewData) && (
            <div
              className="rounded-lg border p-3 space-y-2 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              {previewLoading ? (
                <div style={{ color: 'var(--text-muted)' }}>Running live dry-run preview…</div>
              ) : previewError ? (
                <div style={{ color: 'var(--status-error)' }}>{previewError}</div>
              ) : previewData ? (
                <>
                  <div data-testid="rule-dry-run-summary" className="font-semibold">
                    Dry Run: {previewData.matched_count} matched · {previewData.would_update_count}{' '}
                    would be updated{' '}
                    <span className="font-normal" style={{ color: 'var(--text-secondary)' }}>
                      ({previewData.already_matching_count} already match)
                    </span>
                  </div>
                  {previewData.sample_matches.length > 0 && (
                    <div
                      className="max-h-40 overflow-y-auto rounded border"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface)',
                      }}
                    >
                      <table className="w-full text-[11px] tabular-nums">
                        <tbody>
                          {previewData.sample_matches.map((m) => (
                            <tr
                              key={m.id}
                              className="border-t"
                              style={{ borderColor: 'var(--border-subtle)' }}
                            >
                              <td
                                className="px-2 py-1 whitespace-nowrap"
                                style={{ color: 'var(--text-secondary)' }}
                              >
                                {m.posted_date}
                              </td>
                              <td className="px-2 py-1 font-medium truncate max-w-[140px]">
                                {m.merchant || m.description}
                              </td>
                              <td className="px-2 py-1">
                                <span style={{ color: 'var(--text-muted)' }}>
                                  {m.current_category_name}
                                </span>
                                {' → '}
                                <span className="font-semibold">{m.new_category_name}</span>
                              </td>
                              <td className="px-2 py-1 text-right">
                                <SensitiveValue kind="money" amountMinor={m.amount_minor} signed />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              ) : null}
            </div>
          )}
        </form>

        <div className="flex items-center justify-between">
          <div className="text-xs font-semibold">Rule Pipeline ({rules.length})</div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => applyRules.mutate(true)}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
            >
              Dry Run
            </button>
            <button
              type="button"
              data-testid="run-rules-now-btn"
              onClick={() => applyRules.mutate(false)}
              className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
              style={{ backgroundColor: 'var(--fin-gain)' }}
            >
              Run Rules Now
            </button>
          </div>
        </div>

        <div className="divide-y rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
          {rules.map((r, idx, arr) => {
            const scopedAccount = r.account_id
              ? accounts.find((a) => a.id === r.account_id)
              : null;
            const stopFlag = r.stop_processing ?? true;
            return (
              <div
                key={r.id}
                data-testid={`rule-card-${r.id}`}
                className="p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
                style={{ opacity: r.is_active ? 1 : 0.65 }}
              >
                <div className="space-y-1.5 min-w-0 flex-1">
                  <div className="font-medium flex flex-wrap items-center gap-1.5">
                    <span
                      className="rounded px-1.5 py-0.5 text-[10px] font-semibold tabular-nums"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      #{idx + 1}
                    </span>
                    <span>{r.name}</span>
                    {r.account_id && (
                      <span
                        className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        Account: {scopedAccount ? scopedAccount.name : r.account_id}
                      </span>
                    )}
                    {r.amount_direction && (
                      <span
                        className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        {r.amount_direction === 'outflow' ? 'Outflows (-)' : 'Inflows (+)'}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span
                      className="rounded px-1.5 py-0.5 font-bold uppercase"
                      style={{
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      IF
                    </span>
                    <span style={{ color: 'var(--text-secondary)' }}>
                      {r.match_field} {r.match_operator} "{r.match_value}"
                      {r.match_combinator &&
                        r.match_field_2 &&
                        r.match_operator_2 &&
                        r.match_value_2 && (
                          <span>
                            {' '}
                            <strong style={{ color: 'var(--text-primary)' }}>
                              {r.match_combinator}
                            </strong>{' '}
                            {r.match_field_2} {r.match_operator_2} "{r.match_value_2}"
                          </span>
                        )}
                    </span>
                    <span
                      className="rounded px-1.5 py-0.5 font-bold uppercase ml-1"
                      style={{ backgroundColor: 'var(--fin-gain-bg)', color: 'var(--fin-gain)' }}
                    >
                      THEN
                    </span>
                    <span className="font-medium" style={{ color: 'var(--text-primary)' }}>
                      {formatRuleActionLabel(r)}
                    </span>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  <button
                    type="button"
                    data-testid={`rule-stop-toggle-${r.id}`}
                    onClick={() =>
                      patchRule.mutate({
                        ruleId: r.id,
                        body: { stop_processing: !stopFlag },
                      })
                    }
                    className="rounded border px-2 py-0.5 text-[10px] font-medium cursor-pointer"
                    style={{
                      borderColor: stopFlag ? 'var(--brand-primary)' : 'var(--border-subtle)',
                      backgroundColor: stopFlag ? 'var(--brand-subtle)' : 'transparent',
                      color: stopFlag ? 'var(--brand-primary)' : 'var(--text-muted)',
                    }}
                  >
                    {stopFlag ? 'Stops Chain' : 'Continues'}
                  </button>
                  <button
                    type="button"
                    data-testid={`rule-active-toggle-${r.id}`}
                    onClick={() =>
                      patchRule.mutate({
                        ruleId: r.id,
                        body: { is_active: !r.is_active },
                      })
                    }
                    className="rounded border px-2 py-0.5 text-[10px] font-medium cursor-pointer"
                    style={{
                      borderColor: r.is_active ? 'var(--fin-gain)' : 'var(--border-subtle)',
                      backgroundColor: r.is_active ? 'var(--fin-gain-bg)' : 'transparent',
                      color: r.is_active ? 'var(--fin-gain)' : 'var(--text-muted)',
                    }}
                  >
                    {r.is_active ? 'Active' : 'Paused'}
                  </button>
                  <button
                    type="button"
                    data-testid={`rule-move-up-${r.id}`}
                    disabled={idx === 0 || reorderRules.isPending}
                    aria-label={`Move ${r.name} up`}
                    onClick={() => moveRule(r.id, -1)}
                    className="p-1 rounded border cursor-pointer disabled:opacity-35"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <ArrowUp className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    data-testid={`rule-move-down-${r.id}`}
                    disabled={idx === arr.length - 1 || reorderRules.isPending}
                    aria-label={`Move ${r.name} down`}
                    onClick={() => moveRule(r.id, 1)}
                    className="p-1 rounded border cursor-pointer disabled:opacity-35"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <ArrowDown className="h-3 w-3" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${r.name}`}
                    onClick={() => deleteRule.mutate(r.id)}
                    className="p-1.5 rounded cursor-pointer"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
          {rules.length === 0 && (
            <div className="p-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
              No categorization rules yet.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
