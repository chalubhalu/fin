import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  Brain,
  CheckCircle2,
  Download,
  FileText,
  FolderCog,
  Paperclip,
  Scissors,
  Search,
  Sparkles,
  Tag,
  Trash2,
  Undo2,
  Wand2,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { exportTransactionsCsv } from '../../lib/csv';
import {
  AccountsListResponseSchema,
  ApplyRulesResponseSchema,
  BayesAutoCategorizeResponseSchema,
  BayesSuggestionsResponseSchema,
  CategorizationRuleDTOSchema,
  CategoriesListSchema,
  RulePreviewResponseSchema,
  RulesListResponseSchema,
  TransactionBulkResponseSchema,
  TransactionsListSchema,
  type CategorizationRuleDTO,
  type RulePreviewResponse,
  type TransactionDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { MerchantBadge } from '../../components/ui/MerchantBadge';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { CategoryManagerModal } from './CategoryManagerModal';
import { SplitTransactionModal } from './SplitTransactionModal';

type FilterTab = 'all' | 'review' | 'pending' | 'transfers';

export function TransactionsPage() {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const [accountFilter, setAccountFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [tagFilter, setTagFilter] = useState('');
  const [tab, setTab] = useState<FilterTab>('all');

  // Bulk edit, split & category manager state
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkCategoryId, setBulkCategoryId] = useState('');
  const [bulkTagInput, setBulkTagInput] = useState('');
  const [splitTx, setSplitTx] = useState<TransactionDTO | null>(null);
  const [categoriesModalOpen, setCategoriesModalOpen] = useState(false);
  const [bayesOpen, setBayesOpen] = useState(false);
  const [bayesStatus, setBayesStatus] = useState<string | null>(null);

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
  const [stopProcessing, setStopProcessing] = useState(true);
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
    queryKey: ['transactions', scope, search, accountFilter, categoryFilter, tagFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ scope, limit: '200', offset: '0' });
      if (search.trim()) qs.set('search', search.trim());
      if (accountFilter) qs.set('account_id', accountFilter);
      if (categoryFilter === '__uncategorized__') {
        qs.set('category_ids', '__uncategorized__');
      } else if (categoryFilter) {
        qs.set('category_id', categoryFilter);
      }
      if (tagFilter) qs.set('tag', tagFilter);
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

  const invalidateLedger = () => {
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
    void queryClient.invalidateQueries({ queryKey: ['budgets'] });
  };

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
      invalidateLedger();
      if (vars.meta && vars.body.category_id) {
        setRulePrompt({
          tx: vars.meta.tx,
          categoryId: vars.body.category_id,
          categoryName: vars.meta.categoryName,
        });
      }
    },
  });

  const bulkTxMutation = useMutation({
    mutationFn: (body: {
      tx_ids: string[];
      category_id?: string | null;
      add_tags?: string[];
      remove_tags?: string[];
      is_excluded_from_cashflow?: boolean;
      is_reviewed?: boolean;
    }) =>
      apiRequest('/api/v1/transactions/bulk', {
        method: 'POST',
        body,
        schema: TransactionBulkResponseSchema,
      }),
    onSuccess: (_data, vars) => {
      invalidateLedger();
      if (!vars.remove_tags) {
        setBulkTagInput('');
      }
    },
  });

  const unsplitTx = useMutation({
    mutationFn: (txId: string) =>
      apiRequest(`/api/v1/transactions/${encodeURIComponent(txId)}/split`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      setSelectedIds([]);
      invalidateLedger();
    },
  });

  const bayesQuery = useQuery({
    queryKey: ['transactions', 'suggest-categories', scope],
    queryFn: () =>
      apiRequest(
        `/api/v1/transactions/suggest-categories?scope=${scope}&min_confidence_bps=6500`,
        { schema: BayesSuggestionsResponseSchema },
      ),
    enabled: bayesOpen,
  });

  const autoCategorizeMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/transactions/auto-categorize', {
        method: 'POST',
        body: { scope, min_confidence_bps: 7500, dry_run: false },
        schema: BayesAutoCategorizeResponseSchema,
      }),
    onSuccess: (res) => {
      setBayesStatus(`Auto-categorized ${res.updated_count} transaction(s).`);
      invalidateLedger();
      void queryClient.invalidateQueries({ queryKey: ['transactions', 'suggest-categories'] });
    },
  });

  const attachReceiptMutation = useMutation({
    mutationFn: ({ txId, file }: { txId: string; file: File }) => {
      const formData = new FormData();
      formData.append('file', file);
      return apiRequest(`/api/v1/transactions/${encodeURIComponent(txId)}/receipt`, {
        method: 'POST',
        formData,
      });
    },
    onSuccess: () => {
      invalidateLedger();
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
  });

  const unlinkReceiptMutation = useMutation({
    mutationFn: (txId: string) =>
      apiRequest(`/api/v1/transactions/${encodeURIComponent(txId)}/receipt`, {
        method: 'DELETE',
      }),
    onSuccess: invalidateLedger,
  });

  const matchTransfers = useMutation({
    mutationFn: () => apiRequest('/api/v1/transactions/match-transfers', { method: 'POST' }),
    onSuccess: invalidateLedger,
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
      invalidateLedger();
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
      invalidateLedger();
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
    setStopProcessing(true);
    setRuleError(null);
    setRuleStatus(null);
    setRulesOpen(true);
  };

  const items = txQuery.data?.items ?? [];
  const filtered = useMemo(() => {
    const visible = items.filter((t) => t.status !== 'split_parent');
    if (tab === 'review') return visible.filter((t) => !t.is_reviewed);
    if (tab === 'pending') return visible.filter((t) => t.status === 'pending');
    if (tab === 'transfers') return visible.filter((t) => t.is_internal_transfer);
    return visible;
  }, [items, tab]);

  const availableTags = useMemo(() => {
    const set = new Set<string>();
    for (const tx of items) {
      for (const tg of tx.tags ?? []) {
        if (tg.trim()) set.add(tg.trim());
      }
    }
    if (tagFilter.trim()) set.add(tagFilter.trim());
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [items, tagFilter]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const allFilteredSelected =
    filtered.length > 0 && filtered.every((tx) => selectedSet.has(tx.id));

  const toggleSelectRow = (txId: string) => {
    setSelectedIds((prev) =>
      prev.includes(txId) ? prev.filter((id) => id !== txId) : [...prev, txId],
    );
  };

  const toggleSelectAll = () => {
    if (allFilteredSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(filtered.map((tx) => tx.id));
    }
  };

  const moveRule = (ruleId: string, direction: -1 | 1) => {
    const current = [...(rulesQuery.data?.rules ?? [])];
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
        (categoriesQuery.data?.categories ?? []).find((c) => c.id === rule.assign_category_id)
          ?.name ?? rule.assign_category_id;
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
      stop_processing: stopProcessing,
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
          <div className="w-40">
            <Select
              compact
              data-testid="tx-tag-filter"
              aria-label="Filter by tag"
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)}
            >
              <option value="">All tags</option>
              {availableTags.map((tg) => (
                <option key={tg} value={tg}>
                  #{tg}
                </option>
              ))}
            </Select>
          </div>
          {(search || accountFilter || categoryFilter || tagFilter) && (
            <button
              type="button"
              onClick={() => {
                setSearch('');
                setAccountFilter('');
                setCategoryFilter('');
                setTagFilter('');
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
            data-testid="bayes-suggest-btn"
            onClick={() => {
              setBayesStatus(null);
              setBayesOpen((v) => !v);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: bayesOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              borderColor: bayesOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
              color: bayesOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <Brain className="h-3.5 w-3.5" />
            <span>Smart Suggest (Bayes)</span>
          </button>

          <button
            type="button"
            data-testid="open-categories-btn"
            onClick={() => setCategoriesModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              color: 'var(--text-secondary)',
            }}
          >
            <FolderCog className="h-3.5 w-3.5" />
            <span>Categories</span>
          </button>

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

      {/* Smart Bayes Auto-Categorizer Panel (v3.2.0) */}
      {bayesOpen && (
        <div
          data-testid="bayes-suggestions-panel"
          className="rounded-[14px] border p-4 space-y-3 text-xs"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--brand-primary)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-semibold text-sm flex items-center gap-1.5">
                <Brain className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
                <span>Local Naive Bayes Auto-Categorizer</span>
              </div>
              <p style={{ color: 'var(--text-muted)' }}>
                Trained 100% locally on your categorized ledger (reviewed rows weighted 2×).
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                data-testid="bayes-auto-apply-btn"
                disabled={
                  autoCategorizeMutation.isPending ||
                  (bayesQuery.data?.suggestions.length ?? 0) === 0
                }
                onClick={() => autoCategorizeMutation.mutate()}
                className="rounded-lg px-3 py-1.5 font-semibold text-white cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: 'var(--fin-gain)' }}
              >
                Auto-Categorize All
              </button>
              <button
                type="button"
                onClick={() => setBayesOpen(false)}
                aria-label="Close smart suggestions"
                className="p-1 rounded cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {bayesStatus && (
            <div
              className="rounded-lg px-3 py-1.5 font-medium"
              style={{ backgroundColor: 'var(--fin-gain-bg)', color: 'var(--fin-gain)' }}
            >
              {bayesStatus}
            </div>
          )}

          {bayesQuery.isLoading ? (
            <div style={{ color: 'var(--text-muted)' }}>Analyzing uncategorized transactions…</div>
          ) : (bayesQuery.data?.suggestions.length ?? 0) === 0 ? (
            <div style={{ color: 'var(--text-muted)' }}>
              No high-confidence suggestions right now. Categorize a few transactions to train the local classifier.
            </div>
          ) : (
            <div className="divide-y rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
              {bayesQuery.data!.suggestions.map((s) => {
                const txMatch = items.find((i) => i.id === s.transaction_id);
                return (
                  <div
                    key={s.transaction_id}
                    data-testid={`bayes-suggestion-${s.transaction_id}`}
                    className="px-3 py-2 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <div className="font-medium">
                        {txMatch ? (txMatch.merchant_normalized ?? txMatch.merchant_raw) : s.transaction_id}
                        {' → '}
                        <span style={{ color: 'var(--brand-primary)' }}>
                          {s.suggested_category_name}
                        </span>
                      </div>
                      <div className="text-[11px] flex flex-wrap items-center gap-2" style={{ color: 'var(--text-muted)' }}>
                        <span
                          className="rounded-full px-1.5 py-0.5 font-semibold tabular-nums"
                          style={{ backgroundColor: 'var(--fin-gain-bg)', color: 'var(--fin-gain)' }}
                        >
                          {Math.round(s.confidence_bps / 100)}% confidence
                        </span>
                        {s.matched_tokens.length > 0 && (
                          <span>Tokens: {s.matched_tokens.join(', ')}</span>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      data-testid={`bayes-accept-${s.transaction_id}`}
                      onClick={() =>
                        patchTx.mutate(
                          {
                            id: s.transaction_id,
                            body: { category_id: s.suggested_category_id },
                          },
                          {
                            onSuccess: () => {
                              void queryClient.invalidateQueries({
                                queryKey: ['transactions', 'suggest-categories'],
                              });
                            },
                          },
                        )
                      }
                      className="rounded-lg px-2.5 py-1 font-semibold text-white cursor-pointer"
                      style={{ backgroundColor: 'var(--brand-primary)' }}
                    >
                      Accept
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Sticky Multi-Select Bulk Action Bar (v3.1.0) */}
      {selectedIds.length > 0 && (
        <div
          data-testid="tx-bulk-bar"
          className="sticky top-2 z-20 rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs shadow-sm"
          style={{
            borderColor: 'var(--brand-primary)',
            backgroundColor: 'var(--bg-surface)',
          }}
        >
          <div className="flex items-center gap-2">
            <span className="font-semibold" style={{ color: 'var(--brand-primary)' }}>
              {selectedIds.length} selected
            </span>
            <button
              type="button"
              onClick={() => setSelectedIds([])}
              className="underline cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}
            >
              Clear
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Bulk category"
              data-testid="bulk-category-select"
              value={bulkCategoryId}
              onChange={(e) => setBulkCategoryId(e.target.value)}
              className="rounded-lg border px-2 py-1 text-xs"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              <option value="">Set Category…</option>
              {(categoriesQuery.data?.categories ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              data-testid="bulk-apply-category-btn"
              disabled={!bulkCategoryId || bulkTxMutation.isPending}
              onClick={() =>
                bulkTxMutation.mutate({ tx_ids: selectedIds, category_id: bulkCategoryId })
              }
              className="rounded-lg px-2.5 py-1 font-medium text-white cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              Apply Category
            </button>
            <div className="inline-flex items-center gap-1">
              <input
                type="text"
                data-testid="bulk-tag-input"
                placeholder="Tag name…"
                value={bulkTagInput}
                onChange={(e) => setBulkTagInput(e.target.value)}
                className="w-28 rounded-lg border px-2 py-1 text-xs"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
              />
              <button
                type="button"
                data-testid="bulk-add-tag-btn"
                disabled={!bulkTagInput.trim() || bulkTxMutation.isPending}
                onClick={() =>
                  bulkTxMutation.mutate({
                    tx_ids: selectedIds,
                    add_tags: [bulkTagInput.trim()],
                  })
                }
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-medium cursor-pointer disabled:opacity-50"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                <Tag className="h-3 w-3" />
                <span>Add Tag</span>
              </button>
            </div>
            <button
              type="button"
              data-testid="bulk-review-btn"
              disabled={bulkTxMutation.isPending}
              onClick={() => bulkTxMutation.mutate({ tx_ids: selectedIds, is_reviewed: true })}
              className="rounded-lg border px-2.5 py-1 font-medium cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--fin-gain)' }}
            >
              Mark Reviewed
            </button>
            <button
              type="button"
              data-testid="bulk-exclude-btn"
              disabled={bulkTxMutation.isPending}
              onClick={() =>
                bulkTxMutation.mutate({
                  tx_ids: selectedIds,
                  is_excluded_from_cashflow: true,
                })
              }
              className="rounded-lg border px-2.5 py-1 font-medium cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
            >
              Exclude from Cashflow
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
              <th className="w-9 px-3 py-2.5 text-center">
                <input
                  type="checkbox"
                  data-testid="tx-select-all"
                  aria-label="Select all transactions"
                  checked={allFilteredSelected}
                  onChange={toggleSelectAll}
                  className="cursor-pointer"
                />
              </th>
              <th className="text-left px-4 py-2.5 font-medium">Date</th>
              <th className="text-left px-4 py-2.5 font-medium">Account</th>
              <th className="text-left px-4 py-2.5 font-medium">Merchant</th>
              <th className="text-left px-4 py-2.5 font-medium">Category</th>
              <th className="text-right px-4 py-2.5 font-medium">Amount</th>
              <th className="text-center px-4 py-2.5 font-medium">Review</th>
            </tr>
          </thead>
          <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
            {filtered.map((tx) => {
              const merchantLabel = tx.merchant_normalized ?? tx.merchant_raw;
              const isSplitChild = Boolean(tx.parent_transaction_id);
              return (
                <tr key={tx.id}>
                  <td className="px-3 py-3 text-center">
                    <input
                      type="checkbox"
                      data-testid={`tx-select-${tx.id}`}
                      aria-label={`Select ${merchantLabel}`}
                      checked={selectedSet.has(tx.id)}
                      onChange={() => toggleSelectRow(tx.id)}
                      className="cursor-pointer"
                    />
                  </td>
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
                    <div className="flex items-center gap-2">
                      <MerchantBadge merchant={merchantLabel} size="sm" />
                      <div className="min-w-0">
                        <div className="font-medium flex flex-wrap items-center gap-1.5">
                          <span>{merchantLabel}</span>
                          {isSplitChild && (
                            <span
                              className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--brand-subtle)',
                                color: 'var(--brand-primary)',
                              }}
                            >
                              Split Part
                            </span>
                          )}
                          {tx.is_excluded_from_cashflow && (
                            <span
                              className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--bg-surface-subtle)',
                                color: 'var(--text-muted)',
                              }}
                            >
                              Excluded
                            </span>
                          )}
                          {tx.receipt_document_id && (
                            <span className="inline-flex items-center gap-1">
                              <a
                                data-testid={`tx-receipt-pill-${tx.id}`}
                                href={`/api/v1/documents/${encodeURIComponent(tx.receipt_document_id)}/content`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                                style={{
                                  backgroundColor: 'var(--fin-gain-bg)',
                                  color: 'var(--fin-gain)',
                                }}
                              >
                                <FileText className="h-2.5 w-2.5" />
                                <span>Receipt</span>
                              </a>
                              <button
                                type="button"
                                data-testid={`tx-receipt-unlink-${tx.id}`}
                                aria-label={`Unlink receipt from ${merchantLabel}`}
                                title="Unlink receipt"
                                onClick={() => unlinkReceiptMutation.mutate(tx.id)}
                                className="text-[10px] cursor-pointer px-1 rounded"
                                style={{ color: 'var(--text-muted)' }}
                              >
                                ×
                              </button>
                            </span>
                          )}
                        </div>
                        <div className="text-xs flex flex-wrap items-center gap-1.5 mt-0.5" style={{ color: 'var(--text-muted)' }}>
                          <span className="truncate max-w-[260px]">{tx.description_raw}</span>
                          {tx.is_internal_transfer && <span>⇄ Transfer</span>}
                          {(tx.tags ?? []).map((tg) => (
                            <span
                              key={tg}
                              data-testid={`tx-tag-${tx.id}-${tg}`}
                              className="inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[10px] font-medium"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                backgroundColor: 'var(--bg-surface-subtle)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              <span>#{tg}</span>
                              <button
                                type="button"
                                aria-label={`Remove tag ${tg}`}
                                onClick={() =>
                                  bulkTxMutation.mutate({
                                    tx_ids: [tx.id],
                                    remove_tags: [tg],
                                  })
                                }
                                className="cursor-pointer opacity-70 hover:opacity-100"
                              >
                                ×
                              </button>
                            </span>
                          ))}
                        </div>
                      </div>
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
                      <label
                        data-testid={`tx-attach-receipt-${tx.id}`}
                        title="Attach encrypted receipt (PDF or image)"
                        className="p-1 rounded cursor-pointer inline-flex items-center"
                        style={{ color: tx.receipt_document_id ? 'var(--fin-gain)' : 'var(--text-muted)' }}
                      >
                        <Paperclip className="h-3.5 w-3.5" />
                        <input
                          type="file"
                          data-testid={`tx-receipt-input-${tx.id}`}
                          aria-label={`Attach receipt to ${merchantLabel}`}
                          accept=".pdf,.png,.jpg,.jpeg,.webp"
                          className="sr-only"
                          onChange={(e) => {
                            const file = e.target.files?.[0];
                            if (file) {
                              attachReceiptMutation.mutate({ txId: tx.id, file });
                            }
                            e.currentTarget.value = '';
                          }}
                        />
                      </label>
                      {isSplitChild ? (
                        <button
                          type="button"
                          data-testid={`tx-unsplit-btn-${tx.id}`}
                          aria-label={`Unsplit ${merchantLabel}`}
                          title="Unsplit transaction and restore original"
                          disabled={unsplitTx.isPending}
                          onClick={() => unsplitTx.mutate(tx.id)}
                          className="inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium cursor-pointer"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          <Undo2 className="h-3 w-3" />
                          <span>Unsplit</span>
                        </button>
                      ) : (
                        <button
                          type="button"
                          data-testid={`tx-split-btn-${tx.id}`}
                          aria-label={`Split ${merchantLabel}`}
                          title="Split transaction across multiple categories"
                          onClick={() => setSplitTx(tx)}
                          className="p-1 rounded cursor-pointer"
                          style={{ color: 'var(--text-muted)' }}
                        >
                          <Scissors className="h-3.5 w-3.5" />
                        </button>
                      )}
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
              );
            })}
          </tbody>
        </table>
        {filtered.length === 0 && (
          <p className="text-xs py-8 text-center" style={{ color: 'var(--text-muted)' }}>
            No matching transactions.
          </p>
        )}
      </div>

      {/* Categorization Rules Modal (Visual IF / THEN Builder v3.1.0) */}
      {rulesOpen && (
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
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  >
                    <option value="">Select Category…</option>
                    {(categoriesQuery.data?.categories ?? []).map((cat) => (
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
                <input
                  type="text"
                  required
                  placeholder="Match pattern (e.g. WHOLEFDS)"
                  value={matchValue}
                  onChange={(e) => setMatchValue(e.target.value)}
                  className="w-full rounded-lg border px-3 py-2 text-xs"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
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
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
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
                Rule Pipeline ({rulesQuery.data?.rules.length ?? 0})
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
              {(rulesQuery.data?.rules ?? []).map((r, idx, arr) => {
                const scopedAccount = r.account_id
                  ? (accountsQuery.data?.accounts ?? []).find((a) => a.id === r.account_id)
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
                          style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                        >
                          IF
                        </span>
                        <span style={{ color: 'var(--text-secondary)' }}>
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
              {(rulesQuery.data?.rules.length ?? 0) === 0 && (
                <div className="p-4 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
                  No categorization rules yet.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {splitTx && (
        <SplitTransactionModal
          tx={splitTx}
          categories={categoriesQuery.data?.categories ?? []}
          onClose={() => setSplitTx(null)}
          onSplitSuccess={() => {
            setSelectedIds([]);
            invalidateLedger();
          }}
        />
      )}

      {categoriesModalOpen && (
        <CategoryManagerModal
          categories={categoriesQuery.data?.categories ?? []}
          onClose={() => setCategoriesModalOpen(false)}
          onChanged={() => {
            void queryClient.invalidateQueries({ queryKey: ['categories'] });
            invalidateLedger();
          }}
        />
      )}
    </div>
  );
}
