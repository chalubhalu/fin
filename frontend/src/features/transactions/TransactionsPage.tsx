import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeftRight, CheckCircle2, Download, Search, Sparkles, Trash2, Wand2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { exportTransactionsCsv } from '../../lib/csv';
import {
  AccountsListResponseSchema,
  ApplyRulesResponseSchema,
  CategorizationRuleDTOSchema,
  CategoriesListSchema,
  RulePreviewResponseSchema,
  RulesListResponseSchema,
  TransactionsListSchema,
  type RulePreviewResponse,
  type TransactionDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

type FilterTab = 'all' | 'review' | 'pending' | 'transfers';

export function TransactionsPage() {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [accountFilter, setAccountFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [tab, setTab] = useState<FilterTab>('all');

  // Rules Modal state
  const [rulesOpen, setRulesOpen] = useState(false);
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
  const [rulePrompt, setRulePrompt] = useState<{
    tx: TransactionDTO;
    categoryId: string;
    categoryName: string;
  } | null>(null);
  const [previewData, setPreviewData] = useState<RulePreviewResponse | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [ruleError, setRuleError] = useState<string | null>(null);
  const [ruleStatus, setRuleStatus] = useState<string | null>(null);

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const txQuery = useQuery({
    queryKey: ['transactions', scope, search, accountFilter, categoryFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ scope, limit: '200', offset: '0' });
      if (search.trim()) qs.set('search', search.trim());
      if (accountFilter) qs.set('account_id', accountFilter);
      if (categoryFilter === '__uncategorized__') {
        qs.set('category_ids', '__uncategorized__');
      } else if (categoryFilter) {
        qs.set('category_id', categoryFilter);
      }
      return apiRequest(`/api/v1/transactions?${qs.toString()}`, {
        schema: TransactionsListSchema,
      });
    },
  });

  const categoriesQuery = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest('/api/v1/categories', { schema: CategoriesListSchema }),
  });

  const rulesQuery = useQuery({
    queryKey: ['rules'],
    queryFn: () => apiRequest('/api/v1/rules', { schema: RulesListResponseSchema }),
    enabled: rulesOpen,
  });

  const patchTx = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: { category_id?: string | null; is_reviewed?: boolean; is_excluded_from_cashflow?: boolean };
      meta?: { tx: TransactionDTO; categoryName: string };
    }) =>
      apiRequest(`/api/v1/transactions/${id}`, {
        method: 'PATCH',
        body,
      }),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({ queryKey: ['transactions'] });
      void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
      void queryClient.invalidateQueries({ queryKey: ['budgets'] });
      if (vars.meta && vars.body.category_id) {
        setRulePrompt({
          tx: vars.meta.tx,
          categoryId: vars.body.category_id,
          categoryName: vars.meta.categoryName,
        });
      }
    },
  });

  const matchTransfers = useMutation({
    mutationFn: () => apiRequest('/api/v1/transactions/match-transfers', { method: 'POST' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['transactions'] });
      void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
      void queryClient.invalidateQueries({ queryKey: ['budgets'] });
    },
  });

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
      void queryClient.invalidateQueries({ queryKey: ['transactions'] });
      void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
      void queryClient.invalidateQueries({ queryKey: ['budgets'] });
      setRuleName('');
      setMatchValue('');
      setRuleAccountId('');
      setAmountDirection('');
      setHasSecondFilter(false);
      setMatchValue2('');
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
      void queryClient.invalidateQueries({ queryKey: ['transactions'] });
      void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
      void queryClient.invalidateQueries({ queryKey: ['budgets'] });
      setRuleStatus(
        res.dry_run
          ? `Dry run: ${res.updated_count} transaction(s) would be updated (${res.matched_count} matched).`
          : `Applied rules: updated ${res.updated_count} transaction(s).`,
      );
    },
  });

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
    if (!rulesOpen || !matchValue.trim() || (!assignCategoryId && !markAsTransfer)) {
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
    rulesOpen,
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

  const openRuleModalFromTx = (tx: TransactionDTO, overrideCategoryId?: string | null) => {
    const catId = overrideCategoryId !== undefined ? (overrideCategoryId ?? '') : (tx.category_id ?? '');
    const catObj = (categoriesQuery.data?.categories ?? []).find((c) => c.id === catId);
    const isTransferCat =
      catObj?.group_type === 'transfer' &&
      ['internal transfer', 'transfer', 'credit card payment'].includes(
        catObj.name.trim().toLowerCase(),
      );
    const pattern = (tx.merchant_normalized || tx.merchant_raw || tx.description_raw || '').trim();
    setRuleName(pattern ? `${pattern} → ${catObj?.name ?? 'Rule'}` : 'New Rule');
    setMatchField(tx.merchant_normalized ? 'merchant' : 'description');
    setMatchOperator('contains');
    setMatchValue(pattern);
    setRuleAccountId(tx.account_id ?? '');
    setAmountDirection('');
    setHasSecondFilter(false);
    setMatchValue2('');
    setAssignCategoryId(catId);
    setMarkAsTransfer(Boolean(tx.is_internal_transfer || isTransferCat));
    setRuleError(null);
    setRuleStatus(null);
    setRulesOpen(true);
  };

  const items = txQuery.data?.items ?? [];
  const filtered = useMemo(() => {
    if (tab === 'review') return items.filter((t) => !t.is_reviewed);
    if (tab === 'pending') return items.filter((t) => t.status === 'pending');
    if (tab === 'transfers') return items.filter((t) => t.is_internal_transfer);
    return items;
  }, [items, tab]);

  const handleDownloadCsv = () => {
    const csv = exportTransactionsCsv(filtered);
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `fin-transactions-${scope}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleCreateRule = (e: FormEvent) => {
    e.preventDefault();
    setRuleError(null);
    setRuleStatus(null);
    createRule.mutate({
      name: ruleName.trim(),
      ...buildRuleConditionPayload(),
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-[260px]">
          <div className="relative flex-1 min-w-[200px] max-w-md">
            <Search
              className="h-4 w-4 absolute left-3 top-2.5"
              style={{ color: 'var(--text-muted)' }}
            />
            <input
              type="search"
              placeholder="Search merchant or description…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full rounded-lg border pl-9 pr-3 py-2 text-sm"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
              }}
            />
          </div>
          <div className="w-52">
            <Select
              compact
              aria-label="Filter by account"
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
            >
              <option value="">All accounts</option>
              {(accountsQuery.data?.accounts ?? []).map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.name}
                  {acc.mask_last4 ? ` ••${acc.mask_last4}` : ''}
                </option>
              ))}
            </Select>
          </div>
          <div className="w-48">
            <Select
              compact
              data-testid="tx-category-filter"
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="">All categories</option>
              <option value="__uncategorized__">Uncategorized</option>
              {(categoriesQuery.data?.categories ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          {(search || accountFilter || categoryFilter) && (
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setAccountFilter('');
                setCategoryFilter('');
              }}
              className="rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              Clear filters
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            data-testid="open-rules-btn"
            onClick={() => setRulesOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>Rules</span>
          </button>

          <button
            type="button"
            onClick={() => matchTransfers.mutate()}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <ArrowLeftRight className="h-3.5 w-3.5" />
            <span>Match Transfers</span>
          </button>

          <button
            type="button"
            onClick={handleDownloadCsv}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <Download className="h-3.5 w-3.5" />
            <span>Export CSV</span>
          </button>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex items-center gap-1.5 text-xs">
        {(
          [
            { id: 'all', label: `All (${items.length})` },
            { id: 'review', label: 'Needs Review' },
            { id: 'pending', label: 'Pending' },
            { id: 'transfers', label: 'Transfers' },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className="rounded-full px-3 py-1 font-medium cursor-pointer"
            style={
              tab === t.id
                ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                : { color: 'var(--text-secondary)' }
            }
          >
            {t.label}
          </button>
        ))}
      </div>

      {rulePrompt && (
        <div
          data-testid="tx-setup-rule-prompt"
          className="rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
          style={{
            borderColor: 'var(--brand-primary)',
            backgroundColor: 'var(--brand-subtle)',
            color: 'var(--text-primary)',
          }}
        >
          <span>
            Updated <strong>{rulePrompt.tx.merchant_normalized ?? rulePrompt.tx.merchant_raw}</strong> →{' '}
            <strong>{rulePrompt.categoryName}</strong>. Create a rule to apply this to matching transactions?
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="tx-setup-rule-prompt-btn"
              onClick={() => {
                openRuleModalFromTx(rulePrompt.tx, rulePrompt.categoryId);
                setRulePrompt(null);
              }}
              className="rounded-lg px-2.5 py-1 text-xs font-semibold text-white cursor-pointer"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              Set up as rule
            </button>
            <button
              type="button"
              onClick={() => setRulePrompt(null)}
              className="rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--text-secondary)',
              }}
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Ledger Table */}
      <div
        className="rounded-[14px] border overflow-x-auto"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <table className="w-full text-sm">
          <thead>
            <tr
              className="text-xs border-b"
              style={{
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <th className="text-left px-4 py-2.5 font-medium">Date</th>
              <th className="text-left px-4 py-2.5 font-medium">Account</th>
              <th className="text-left px-4 py-2.5 font-medium">Merchant</th>
              <th className="text-left px-4 py-2.5 font-medium">Category</th>
              <th className="text-right px-4 py-2.5 font-medium">Amount</th>
              <th className="text-center px-4 py-2.5 font-medium">Review</th>
            </tr>
          </thead>
          <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
            {filtered.map((tx) => (
              <tr key={tx.id}>
                <td className="px-4 py-3 text-xs tabular-nums whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                  {tx.posted_date}
                </td>
                <td className="px-4 py-3 whitespace-nowrap">
                  {tx.account_name ? (
                    <span
                      className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <InstitutionBadge
                        institutionId={tx.institution_id}
                        accountName={tx.account_name}
                        logoDataUrl={tx.account_logo_data_url}
                        size="xs"
                      />
                      <span>
                        {tx.account_name}
                        {tx.account_mask_last4 ? ` ••${tx.account_mask_last4}` : ''}
                      </span>
                    </span>
                  ) : (
                    <span className="text-xs" style={{ color: 'var(--text-muted)' }}>—</span>
                  )}
                </td>
                <td className="px-4 py-3">
                  <div className="font-medium">
                    {tx.merchant_normalized ?? tx.merchant_raw}
                  </div>
                  <div className="text-xs flex items-center gap-2" style={{ color: 'var(--text-muted)' }}>
                    <span className="truncate max-w-[260px]">{tx.description_raw}</span>
                    {tx.is_internal_transfer && <span>⇄ Transfer</span>}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <select
                    aria-label="Category"
                    value={tx.category_id ?? ''}
                    onChange={(e) => {
                      const nextId = e.target.value || null;
                      const catName =
                        (categoriesQuery.data?.categories ?? []).find((c) => c.id === nextId)?.name ??
                        'Uncategorized';
                      patchTx.mutate({
                        id: tx.id,
                        body: { category_id: nextId },
                        ...(nextId ? { meta: { tx, categoryName: catName } } : {}),
                      });
                    }}
                    className="rounded-md border px-2 py-1 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <option value="">Uncategorized</option>
                    {(categoriesQuery.data?.categories ?? []).map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.name}
                      </option>
                    ))}
                  </select>
                </td>
                <td
                  className="px-4 py-3 text-right font-semibold whitespace-nowrap"
                  style={{
                    color: tx.amount_minor > 0 ? 'var(--fin-gain)' : 'var(--text-primary)',
                  }}
                >
                  <SensitiveValue kind="money" amountMinor={tx.amount_minor} signed />
                </td>
                <td className="px-4 py-3 text-center">
                  <div className="inline-flex items-center gap-1">
                    <button
                      type="button"
                      aria-label="Create rule from transaction"
                      title="Set up rule from this transaction"
                      onClick={() => openRuleModalFromTx(tx)}
                      className="p-1 rounded cursor-pointer"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      <Wand2 className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label="Mark reviewed"
                      onClick={() =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { is_reviewed: !tx.is_reviewed },
                        })
                      }
                      className="p-1 rounded cursor-pointer"
                      style={{
                        color: tx.is_reviewed ? 'var(--status-fresh)' : 'var(--text-muted)',
                      }}
                    >
                      <CheckCircle2 className="h-4 w-4" />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <p className="text-xs py-8 text-center" style={{ color: 'var(--text-muted)' }}>
            No matching transactions.
          </p>
        )}
      </div>

      {/* Categorization Rules Modal */}
      {rulesOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Categorization Rules"
        >
          <div
            className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-[14px] border p-6 space-y-5"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Categorization Rules</h2>
              <button
                type="button"
                onClick={() => setRulesOpen(false)}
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

            <form onSubmit={handleCreateRule} className="space-y-3 rounded-xl border p-4" style={{ borderColor: 'var(--border-subtle)' }}>
              <div className="text-xs font-semibold">Create New Rule</div>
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
                <select
                  value={assignCategoryId}
                  onChange={(e) => setAssignCategoryId(e.target.value)}
                  className="rounded-lg border px-3 py-2 text-xs"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <option value="">Select Category…</option>
                  {(categoriesQuery.data?.categories ?? []).map((cat) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.name}
                    </option>
                  ))}
                </select>
                <select
                  value={matchField}
                  onChange={(e) =>
                    setMatchField(e.target.value as 'merchant' | 'description' | 'any')
                  }
                  className="rounded-lg border px-3 py-2 text-xs"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <option value="">All Accounts</option>
                  {(accountsQuery.data?.accounts ?? []).map((acc) => (
                    <option key={acc.id} value={acc.id}>
                      {acc.name}{acc.mask_last4 ? ` (••${acc.mask_last4})` : ''}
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
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <option value="">Any Direction</option>
                  <option value="outflow">Outflows only (-)</option>
                  <option value="inflow">Inflows only (+)</option>
                </select>
              </div>
              <div className="flex gap-2 items-center">
                <input
                  type="text"
                  required
                  placeholder="Match pattern (e.g. WHOLEFDS)"
                  value={matchValue}
                  onChange={(e) => setMatchValue(e.target.value)}
                  className="flex-1 rounded-lg border px-3 py-2 text-xs"
                  style={{ borderColor: 'var(--border-strong)' }}
                />
                <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer whitespace-nowrap">
                  <input
                    type="checkbox"
                    checked={markAsTransfer}
                    onChange={(e) => setMarkAsTransfer(e.target.checked)}
                  />
                  <span>Mark as transfer</span>
                </label>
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
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <select
                    data-testid="rule-combinator-select"
                    value={matchCombinator}
                    onChange={(e) => setMatchCombinator(e.target.value as 'AND' | 'OR')}
                    className="rounded-lg border px-2 py-1.5 text-xs font-semibold"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                        Dry Run: {previewData.matched_count} matched · {previewData.would_update_count} would be updated{' '}
                        <span className="font-normal" style={{ color: 'var(--text-secondary)' }}>
                          ({previewData.already_matching_count} already match)
                        </span>
                      </div>
                      {previewData.sample_matches.length > 0 && (
                        <div className="max-h-40 overflow-y-auto rounded border" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
                          <table className="w-full text-[11px] tabular-nums">
                            <tbody>
                              {previewData.sample_matches.map((m) => (
                                <tr key={m.id} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                                  <td className="px-2 py-1 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                                    {m.posted_date}
                                  </td>
                                  <td className="px-2 py-1 font-medium truncate max-w-[140px]">
                                    {m.merchant || m.description}
                                  </td>
                                  <td className="px-2 py-1">
                                    <span style={{ color: 'var(--text-muted)' }}>{m.current_category_name}</span>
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
              <div className="text-xs font-semibold">
                Active Rules ({rulesQuery.data?.rules.length ?? 0})
              </div>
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
                  onClick={() => applyRules.mutate(false)}
                  className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
                  style={{ backgroundColor: 'var(--fin-gain)' }}
                >
                  Apply All Rules
                </button>
              </div>
            </div>

            <div className="divide-y rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
              {(rulesQuery.data?.rules ?? []).map((r) => {
                const scopedAccount = r.account_id
                  ? (accountsQuery.data?.accounts ?? []).find((a) => a.id === r.account_id)
                  : null;
                return (
                  <div key={r.id} className="p-3 flex items-center justify-between text-xs">
                    <div className="space-y-1">
                      <div className="font-medium flex flex-wrap items-center gap-1.5">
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
                      <div style={{ color: 'var(--text-muted)' }}>
                        {r.match_field} {r.match_operator} "{r.match_value}"
                        {r.match_combinator && r.match_field_2 && r.match_operator_2 && r.match_value_2 && (
                          <span>
                            {' '}
                            <strong style={{ color: 'var(--text-primary)' }}>
                              {r.match_combinator}
                            </strong>{' '}
                            {r.match_field_2} {r.match_operator_2} "{r.match_value_2}"
                          </span>
                        )}
                      </div>
                    </div>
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
                );
              })}
              {(rulesQuery.data?.rules.length ?? 0) === 0 && (
                <div className="p-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
                  No categorization rules yet.
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
