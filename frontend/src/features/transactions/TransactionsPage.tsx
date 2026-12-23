import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeftRight,
  Brain,
  CheckCircle2,
  Download,
  FileText,
  FolderCog,
  Paperclip,
  Scissors,
  Search,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Undo2,
  Wand2,
  X,
} from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { openOrShareAuthenticatedDocument } from '../../lib/document-download';
import { exportTransactionsCsv } from '../../lib/csv';
import {
  AccountsListResponseSchema,
  BayesAutoCategorizeResponseSchema,
  BayesSuggestionsResponseSchema,
  CategoriesListSchema,
  RulesListResponseSchema,
  TransactionBulkResponseSchema,
  TransactionsListSchema,
  type TransactionDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { MerchantBadge } from '../../components/ui/MerchantBadge';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import {
  CategorizationRulesModal,
  type RuleSeedPreset,
} from './CategorizationRulesModal';
import { CategoryManagerModal } from './CategoryManagerModal';
import { SplitTransactionModal } from './SplitTransactionModal';
import { TransactionsBulkBar } from './TransactionsBulkBar';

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
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [expandedRawIds, setExpandedRawIds] = useState<Record<string, boolean>>({});

  // Rules Modal state
  const [rulesOpen, setRulesOpen] = useState(false);
  const [ruleSeedPreset, setRuleSeedPreset] = useState<RuleSeedPreset | null>(null);
  const [rulePrompt, setRulePrompt] = useState<{
    tx: TransactionDTO;
    categoryId: string;
    categoryName: string;
  } | null>(null);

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

const BAYES_MIN_CONFIDENCE_BPS = 7500;

  const bayesQuery = useQuery({
    queryKey: ['transactions', 'suggest-categories', scope],
    queryFn: () =>
      apiRequest(
        `/api/v1/transactions/suggest-categories?scope=${scope}&min_confidence_bps=${BAYES_MIN_CONFIDENCE_BPS}`,
        { schema: BayesSuggestionsResponseSchema },
      ),
    enabled: bayesOpen,
  });

  const autoCategorizeMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/transactions/auto-categorize', {
        method: 'POST',
        body: { scope, min_confidence_bps: BAYES_MIN_CONFIDENCE_BPS, dry_run: false },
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

  const openRuleModalFromTx = (tx: TransactionDTO, overrideCategoryId?: string | null) => {
    const catId = overrideCategoryId !== undefined ? (overrideCategoryId ?? '') : (tx.category_id ?? '');
    const catObj = (categoriesQuery.data?.categories ?? []).find((c) => c.id === catId);
    const isTransferCat =
      catObj?.group_type === 'transfer' &&
      ['internal transfer', 'transfer', 'credit card payment'].includes(
        catObj.name.trim().toLowerCase(),
      );
    const pattern = (tx.merchant_normalized || tx.merchant_raw || tx.description_raw || '').trim();
    setRuleSeedPreset({
      key: Date.now(),
      ruleName: pattern ? `${pattern} → ${catObj?.name ?? 'Rule'}` : 'New Rule',
      matchField: tx.merchant_normalized ? 'merchant' : 'description',
      matchOperator: 'contains',
      matchValue: pattern,
      ruleAccountId: tx.account_id ?? '',
      assignCategoryId: catId,
      markAsTransfer: Boolean(tx.is_internal_transfer || isTransferCat),
    });
    setRulesOpen(true);
  };

  const items = txQuery.data?.items ?? [];
  const filtered = useMemo(() => {
    const visible = items
      .filter((t) => t.status !== 'split_parent')
      .sort((a, b) => b.posted_date.localeCompare(a.posted_date));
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

  const groupedByDate = useMemo(() => {
    const groups: { date: string; label: string; netMinor: number; txs: TransactionDTO[] }[] = [];
    const map = new Map<string, { date: string; label: string; netMinor: number; txs: TransactionDTO[] }>();
    const sorted = [...filtered].sort((a, b) => b.posted_date.localeCompare(a.posted_date));
    for (const tx of sorted) {
      let grp = map.get(tx.posted_date);
      if (!grp) {
        const dt = new Date(`${tx.posted_date}T12:00:00`);
        const label = Number.isNaN(dt.getTime())
          ? tx.posted_date
          : dt.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
        grp = { date: tx.posted_date, label, netMinor: 0, txs: [] };
        map.set(tx.posted_date, grp);
        groups.push(grp);
      }
      grp.txs.push(tx);
      grp.netMinor += tx.amount_minor;
    }
    return groups;
  }, [filtered]);

  const activeFilterCount = [accountFilter, categoryFilter, tagFilter].filter(Boolean).length;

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

  return (
    <div className="space-y-3.5">
      <div className="flex flex-col gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[160px]">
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
          <button
            type="button"
            data-testid="tx-filters-toggle"
            onClick={() => setFiltersOpen((v) => !v)}
            aria-expanded={filtersOpen}
            className="sm:hidden inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium cursor-pointer shrink-0"
            style={{
              backgroundColor: filtersOpen || activeFilterCount > 0 ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              borderColor: filtersOpen || activeFilterCount > 0 ? 'var(--brand-primary)' : 'var(--border-subtle)',
              color: filtersOpen || activeFilterCount > 0 ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>Filters</span>
            {activeFilterCount > 0 && (
              <span
                className="rounded-full px-1.5 py-0.2 text-[10px] font-semibold text-white"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                {activeFilterCount}
              </span>
            )}
          </button>
          <div
            className={
              filtersOpen
                ? 'grid grid-cols-1 sm:grid-cols-3 gap-2 w-full lg:w-auto'
                : 'hidden sm:grid sm:grid-cols-3 gap-2 w-full lg:w-auto'
            }
          >
            <div>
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
            <div>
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
            <div>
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
              className="rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer shrink-0"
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

        <div className="flex items-center gap-1.5 overflow-x-auto whitespace-nowrap pb-0.5">
          <button
            type="button"
            data-testid="bayes-suggest-btn"
            onClick={() => {
              setBayesStatus(null);
              setBayesOpen((v) => !v);
            }}
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer shrink-0"
            style={{
              backgroundColor: bayesOpen ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              borderColor: bayesOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
              color: bayesOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <Brain className="h-3.5 w-3.5" />
            <span>Smart Suggest</span>
          </button>

          <button
            type="button"
            data-testid="open-categories-btn"
            onClick={() => setCategoriesModalOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer shrink-0"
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
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer shrink-0"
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
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer shrink-0"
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
            className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium cursor-pointer shrink-0"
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
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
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
        {items.length >= 200 && (
          <span className="ml-auto text-[11px]" style={{ color: 'var(--text-muted)' }}>
            Showing latest 200
          </span>
        )}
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
          <div className="flex flex-wrap items-center gap-2">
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
                <span>Smart Auto-Categorizer</span>
              </div>
              <p style={{ color: 'var(--text-muted)' }}>
                Trained 100% locally on your categorized ledger (reviewed rows weighted 2×).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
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

      <TransactionsBulkBar
        selectedIds={selectedIds}
        categories={categoriesQuery.data?.categories ?? []}
        bulkCategoryId={bulkCategoryId}
        onBulkCategoryChange={setBulkCategoryId}
        bulkTagInput={bulkTagInput}
        onBulkTagChange={setBulkTagInput}
        isPending={bulkTxMutation.isPending}
        onClearSelection={() => setSelectedIds([])}
        onApplyCategory={(categoryId) =>
          bulkTxMutation.mutate({ tx_ids: selectedIds, category_id: categoryId })
        }
        onAddTag={(tag) =>
          bulkTxMutation.mutate({ tx_ids: selectedIds, add_tags: [tag] })
        }
        onMarkReviewed={() => bulkTxMutation.mutate({ tx_ids: selectedIds, is_reviewed: true })}
        onExcludeFromCashflow={() =>
          bulkTxMutation.mutate({ tx_ids: selectedIds, is_excluded_from_cashflow: true })
        }
      />

      {/* Date-Grouped Transaction Feed */}
      <div
        data-testid="tx-feed"
        className="rounded-[14px] border overflow-hidden"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div
          className="flex items-center justify-between gap-2 px-3.5 py-2.5 border-b text-xs"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          <label className="inline-flex items-center gap-2 cursor-pointer font-medium">
            <input
              type="checkbox"
              data-testid="tx-select-all"
              aria-label="Select all transactions"
              checked={allFilteredSelected}
              onChange={toggleSelectAll}
              className="appearance-none h-4 w-4 rounded border cursor-pointer shrink-0 checked:border-transparent"
              style={{
                borderColor: allFilteredSelected ? 'var(--brand-primary)' : 'var(--border-strong)',
                backgroundColor: allFilteredSelected ? 'var(--brand-primary)' : 'var(--bg-surface)',
                backgroundImage: allFilteredSelected
                  ? `url("data:image/svg+xml,%3csvg viewBox='0 0 16 16' fill='white' xmlns='http://www.w3.org/2000/svg'%3e%3cpath d='M12.207 4.793a1 1 0 010 1.414l-5 5a1 1 0 01-1.414 0l-2-2a1 1 0 011.414-1.414L6.5 9.086l4.293-4.293a1 1 0 011.414 0z'/%3e%3c/svg%3e")`
                  : 'none',
                backgroundSize: '100% 100%',
                backgroundPosition: 'center',
                backgroundRepeat: 'no-repeat',
              }}
            />
            <span>Select all</span>
          </label>
          <span className="tabular-nums text-[11px]" style={{ color: 'var(--text-muted)' }}>
            {filtered.length} transaction{filtered.length === 1 ? '' : 's'}
          </span>
        </div>

        <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
          {groupedByDate.map((group) => (
            <div key={group.date}>
              <div
                className="flex items-center justify-between gap-2 px-3.5 py-2 text-[11px] font-semibold uppercase tracking-wider border-b"
                style={{
                  backgroundColor: 'var(--bg-surface-subtle)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--text-muted)',
                }}
              >
                <span>{group.label}</span>
                <span className="tabular-nums">
                  <SensitiveValue kind="money" amountMinor={group.netMinor} signed />
                </span>
              </div>
              <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                {group.txs.map((tx) => {
                  const merchantLabel = tx.merchant_normalized ?? tx.merchant_raw;
                  const isSplitChild = Boolean(tx.parent_transaction_id);
                  const hasDistinctRaw = Boolean(
                    tx.description_raw && tx.description_raw.trim() !== merchantLabel.trim(),
                  );
                  const showRaw = Boolean(expandedRawIds[tx.id]);
                  return (
                    <div
                      key={tx.id}
                      data-testid={`tx-row-${tx.id}`}
                      className="px-3.5 py-3 space-y-2"
                    >
                      {/* Primary Line */}
                      <div className="flex items-center gap-2.5 min-w-0">
                        <input
                          type="checkbox"
                          data-testid={`tx-select-${tx.id}`}
                          aria-label={`Select ${merchantLabel}`}
                          checked={selectedSet.has(tx.id)}
                          onChange={() => toggleSelectRow(tx.id)}
                          className="appearance-none h-4 w-4 rounded border cursor-pointer shrink-0 checked:border-transparent"
                          style={{
                            borderColor: selectedSet.has(tx.id)
                              ? 'var(--brand-primary)'
                              : 'var(--border-strong)',
                            backgroundColor: selectedSet.has(tx.id)
                              ? 'var(--brand-primary)'
                              : 'var(--bg-surface-subtle)',
                            backgroundImage: selectedSet.has(tx.id)
                              ? `url("data:image/svg+xml,%3csvg viewBox='0 0 16 16' fill='white' xmlns='http://www.w3.org/2000/svg'%3e%3cpath d='M12.207 4.793a1 1 0 010 1.414l-5 5a1 1 0 01-1.414 0l-2-2a1 1 0 011.414-1.414L6.5 9.086l4.293-4.293a1 1 0 011.414 0z'/%3e%3c/svg%3e")`
                              : 'none',
                            backgroundSize: '100% 100%',
                            backgroundPosition: 'center',
                            backgroundRepeat: 'no-repeat',
                          }}
                        />
                        <MerchantBadge merchant={merchantLabel} size="sm" />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5 min-w-0">
                            {hasDistinctRaw ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedRawIds((prev) => ({ ...prev, [tx.id]: !prev[tx.id] }))
                                }
                                className="font-semibold text-sm truncate text-left cursor-pointer hover:opacity-80"
                                title="Tap to view raw bank description"
                              >
                                {merchantLabel}
                              </button>
                            ) : (
                              <span className="font-semibold text-sm truncate">{merchantLabel}</span>
                            )}
                            {isSplitChild && (
                              <span
                                className="rounded-full px-1.5 py-0.5 text-[10px] font-medium shrink-0"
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
                                className="rounded-full px-1.5 py-0.5 text-[10px] font-medium shrink-0"
                                style={{
                                  backgroundColor: 'var(--bg-surface-subtle)',
                                  color: 'var(--text-muted)',
                                }}
                              >
                                Excluded
                              </span>
                            )}
                            {tx.status === 'pending' && (
                              <span
                                className="rounded-full px-1.5 py-0.5 text-[10px] font-medium shrink-0"
                                style={{
                                  backgroundColor: 'var(--status-stale-bg)',
                                  color: 'var(--status-stale)',
                                }}
                              >
                                Pending
                              </span>
                            )}
                            {tx.receipt_document_id && (
                              <span className="inline-flex items-center gap-0.5 shrink-0">
                                <a
                                  data-testid={`tx-receipt-pill-${tx.id}`}
                                  href={`/api/v1/documents/${encodeURIComponent(tx.receipt_document_id)}/content`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  onClick={(e) => {
                                    e.preventDefault();
                                    void openOrShareAuthenticatedDocument(
                                      tx.receipt_document_id!,
                                      `receipt-${tx.id}`,
                                    );
                                  }}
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
                          {showRaw && (
                            <div className="text-[11px] mt-0.5 break-words" style={{ color: 'var(--text-muted)' }}>
                              {tx.description_raw}
                            </div>
                          )}
                        </div>
                        <div
                          className="text-sm font-semibold tabular-nums shrink-0 text-right"
                          style={{
                            color: tx.amount_minor > 0 ? 'var(--fin-gain)' : 'var(--text-primary)',
                          }}
                        >
                          <SensitiveValue kind="money" amountMinor={tx.amount_minor} signed />
                        </div>
                      </div>

                      {/* Secondary Line (Account, Tags, Category, Actions) */}
                      <div className="flex flex-wrap items-center justify-between gap-2 pl-6 sm:pl-7">
                        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                          {tx.account_name && (
                            <span
                              className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium max-w-[165px]"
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
                              <span className="truncate">
                                {tx.account_name}
                                {tx.account_mask_last4 ? ` ••${tx.account_mask_last4}` : ''}
                              </span>
                            </span>
                          )}
                          {tx.is_internal_transfer && (
                            <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                              ⇄ Transfer
                            </span>
                          )}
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

                        <div className="flex items-center gap-1.5 shrink-0 ml-auto">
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
                            className="rounded-md border px-2 py-1 text-xs max-w-[140px]"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              backgroundColor: 'var(--bg-surface-subtle)',
                              color: 'var(--text-primary)',
                            }}
                          >
                            <option value="">Uncategorized</option>
                            {(categoriesQuery.data?.categories ?? []).map((cat) => (
                              <option key={cat.id} value={cat.id}>
                                {cat.name}
                              </option>
                            ))}
                          </select>

                          <div className="inline-flex items-center gap-0.5">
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
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
        {filtered.length === 0 && (
          <p className="text-xs py-8 text-center" style={{ color: 'var(--text-muted)' }}>
            No matching transactions.
          </p>
        )}
      </div>

      <CategorizationRulesModal
        open={rulesOpen}
        onClose={() => setRulesOpen(false)}
        rules={rulesQuery.data?.rules ?? []}
        categories={categoriesQuery.data?.categories ?? []}
        accounts={accountsQuery.data?.accounts ?? []}
        seedPreset={ruleSeedPreset}
        onLedgerChanged={invalidateLedger}
      />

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
