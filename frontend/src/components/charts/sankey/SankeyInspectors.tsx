import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileText, SlidersHorizontal, X } from 'lucide-react';
import { apiRequest } from '../../../lib/api-client';
import { formatMinorMoney } from '../../../lib/money';
import { useUiStore } from '../../../stores/ui-store';
import {
  CategoriesListSchema,
  TransactionsListSchema,
  type CashflowSummary,
  type SankeyNodeDTO,
  type ViewScope,
} from '../../../types/api';
import type { NavRoute } from '../../layout/AppShell';
import { SensitiveValue } from '../../ui/SensitiveValue';
import {
  MODEL_SOURCE_LABELS,
  formatPct,
  getProvenanceMeta,
  isModelProvenanceNode,
} from './sankeyHelpers';

export function ProvenanceBadge({ provenance }: { provenance?: string | null | undefined }) {
  const meta = getProvenanceMeta(provenance);
  if (!meta) return null;
  return (
    <span
      className="inline-flex items-center rounded-full px-1.5 py-0.5 text-[10px] font-semibold shrink-0 whitespace-nowrap"
      style={{
        backgroundColor: meta.bg,
        color: meta.color,
      }}
    >
      {meta.label}
    </span>
  );
}

export function SankeyInspectorHeader({
  node,
  privacyMode,
  onClose,
}: {
  node: SankeyNodeDTO;
  privacyMode: boolean;
  onClose: () => void;
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0 flex-wrap">
        <span
          className="h-2.5 w-2.5 rounded-full shrink-0"
          style={{ backgroundColor: node.color }}
        />
        <span className="text-xs font-semibold truncate">{node.label}</span>
        <span className="text-xs tabular-nums" style={{ color: 'var(--text-secondary)' }}>
          {privacyMode
            ? '$•••'
            : formatMinorMoney(node.amount_minor, 'USD', { showCents: false })}
        </span>
        {formatPct(node.pct_of_income_bps) && (
          <span
            className="text-[11px] px-1.5 py-0.5 rounded-full tabular-nums"
            style={{
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-secondary)',
            }}
          >
            {formatPct(node.pct_of_income_bps)} of total flow
          </span>
        )}
        <ProvenanceBadge provenance={node.provenance} />
      </div>
      <button
        type="button"
        onClick={onClose}
        aria-label="Close transaction inspector"
        className="p-1 rounded-md cursor-pointer shrink-0"
        style={{ color: 'var(--text-secondary)' }}
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

export function SankeyModelInspectorBody({
  node,
  onNavigate,
}: {
  node: SankeyNodeDTO;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const setFocusDocumentId = useUiStore((s) => s.setFocusDocumentId);
  const setCashflowFocusTab = useUiStore((s) => s.setCashflowFocusTab);
  const modelItems = node.model_items ?? [];
  const docId =
    node.source_document_id ??
    modelItems.find((item) => item.source_document_id)?.source_document_id ??
    null;
  const docTitle =
    node.source_document_title ??
    modelItems.find((item) => item.source_document_title)?.source_document_title ??
    null;

  return (
    <div data-testid="sankey-model-breakdown" className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs" style={{ color: 'var(--text-secondary)' }}>
          <span>
            {node.provenance === 'model_ytd'
              ? 'Modeled from Cashflow Model & YTD Summary'
              : 'Modeled from Cashflow Model'}
          </span>
          {docId && (
            <button
              type="button"
              data-testid={`sankey-source-citation-${docId}`}
              onClick={() => {
                setFocusDocumentId(docId);
                onNavigate?.('documents');
              }}
              className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium hover:underline cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--brand-primary)',
              }}
            >
              <FileText className="h-3 w-3" />
              <span>{docTitle || 'View Source Document'}</span>
            </button>
          )}
        </div>
        <button
          type="button"
          data-testid="sankey-edit-in-model-btn"
          onClick={() => {
            setCashflowFocusTab('model');
            onNavigate?.('cashflow');
          }}
          className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface)',
            color: 'var(--text-primary)',
          }}
        >
          <SlidersHorizontal className="h-3 w-3" />
          <span>Edit in Cashflow Model</span>
        </button>
      </div>

      {modelItems.length > 0 && (
        <div
          className="overflow-x-auto rounded-lg border"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
        >
          <table className="w-full text-xs tabular-nums">
            <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
              <tr>
                <th className="text-left px-2.5 py-1.5 font-medium">Stream</th>
                <th className="text-left px-2.5 py-1.5 font-medium">Type</th>
                <th className="text-right px-2.5 py-1.5 font-medium">Monthly</th>
              </tr>
            </thead>
            <tbody>
              {modelItems.map((item, idx) => (
                <tr key={`${item.label}-${idx}`} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <td className="px-2.5 py-1.5 font-medium">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span>{item.label}</span>
                      {item.is_overridden && (
                        <span
                          className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                          style={{
                            backgroundColor: 'var(--brand-subtle)',
                            color: 'var(--brand-primary)',
                          }}
                        >
                          Overridden
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-2.5 py-1.5" style={{ color: 'var(--text-secondary)' }}>
                    {item.source ? MODEL_SOURCE_LABELS[item.source] ?? item.source : '—'}
                  </td>
                  <td className="px-2.5 py-1.5 text-right font-semibold whitespace-nowrap">
                    <SensitiveValue kind="money" amountMinor={item.monthly_amount_minor} showCents={false} />
                    <span className="font-normal" style={{ color: 'var(--text-muted)' }}>
                      /mo
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export function SankeyModelInspector({
  node,
  onClose,
  onNavigate,
}: {
  node: SankeyNodeDTO;
  onClose: () => void;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const privacyMode = useUiStore((s) => s.privacyMode);
  return (
    <div
      data-testid="sankey-tx-inspector"
      className="mt-3 rounded-xl border p-3 space-y-2.5"
      style={{
        borderColor: 'var(--border-subtle)',
        backgroundColor: 'var(--bg-surface-subtle)',
      }}
    >
      <SankeyInspectorHeader node={node} privacyMode={privacyMode} onClose={onClose} />
      <SankeyModelInspectorBody node={node} onNavigate={onNavigate} />
    </div>
  );
}

export interface SankeyTransactionInspectorProps {
  node: SankeyNodeDTO;
  summary: CashflowSummary;
  scope: ViewScope;
  includeTransfers?: boolean | undefined;
  onClose: () => void;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}

export function SankeyTransactionInspector({
  node,
  summary,
  scope,
  includeTransfers,
  onClose,
  onNavigate,
}: SankeyTransactionInspectorProps) {
  const queryClient = useQueryClient();
  const privacyMode = useUiStore((s) => s.privacyMode);
  const isModelNode = isModelProvenanceNode(node);
  const hasTxRefs = Boolean(node.tx_ids?.length || node.category_ids?.length);

  const txQuery = useQuery({
    queryKey: [
      'sankey-inspector-txs',
      scope,
      summary.month,
      summary.period_start ?? null,
      summary.period_end ?? null,
      includeTransfers ?? null,
      node.id,
      node.tx_ids?.join(',') ?? '',
      node.category_ids?.join(',') ?? '',
      node.account_id ?? '',
    ],
    enabled: !isModelNode || hasTxRefs,
    placeholderData: () => undefined,
    queryFn: () => {
      const qs = new URLSearchParams({ scope, limit: '100', offset: '0' });
      if (node.tx_ids && node.tx_ids.length > 0) {
        qs.set('tx_ids', node.tx_ids.slice(0, 200).join(','));
      } else if (node.category_ids && node.category_ids.length > 0) {
        qs.set('category_ids', node.category_ids.join(','));
      }
      if (node.account_id) qs.set('account_id', node.account_id);
      if (summary.period_start) qs.set('start_date', summary.period_start);
      if (summary.period_end) qs.set('end_date', summary.period_end);
      if (includeTransfers !== undefined) {
        qs.set('include_transfers', String(includeTransfers));
      }
      return apiRequest(`/api/v1/transactions?${qs.toString()}`, {
        schema: TransactionsListSchema,
      });
    },
  });

  const categoriesQuery = useQuery({
    queryKey: ['categories'],
    enabled: !isModelNode || hasTxRefs,
    placeholderData: () => undefined,
    queryFn: () => apiRequest('/api/v1/categories', { schema: CategoriesListSchema }),
  });

  const patchTx = useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: string;
      body: {
        category_id?: string | null;
        is_excluded_from_cashflow?: boolean;
        is_internal_transfer?: boolean;
      };
    }) =>
      apiRequest(`/api/v1/transactions/${id}`, {
        method: 'PATCH',
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
      void queryClient.invalidateQueries({ queryKey: ['transactions'] });
      void queryClient.invalidateQueries({ queryKey: ['sankey-inspector-txs'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
  });

  const categories = categoriesQuery.data?.categories ?? [];
  const items = txQuery.data?.items ?? [];

  return (
    <div
      data-testid="sankey-tx-inspector"
      className="mt-3 rounded-xl border p-3 space-y-2.5"
      style={{
        borderColor: 'var(--border-subtle)',
        backgroundColor: 'var(--bg-surface-subtle)',
      }}
    >
      <SankeyInspectorHeader node={node} privacyMode={privacyMode} onClose={onClose} />

      {txQuery.isLoading && (!isModelNode || hasTxRefs) ? (
        <div className="text-xs py-3 text-center" style={{ color: 'var(--text-muted)' }}>
          Loading transactions…
        </div>
      ) : items.length === 0 && isModelNode ? (
        <SankeyModelInspectorBody node={node} onNavigate={onNavigate} />
      ) : items.length === 0 ? (
        <div className="text-xs py-3 text-center" style={{ color: 'var(--text-muted)' }}>
          No matching transactions for this node.
        </div>
      ) : (
        <>
          <div className="sm:hidden space-y-2" data-testid="sankey-inspector-mobile-cards">
            {items.map((tx) => {
              const merchantLabel = tx.merchant_normalized || tx.description_raw;
              return (
                <div
                  key={tx.id}
                  className="rounded-lg border p-2.5 text-xs space-y-2"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-medium truncate">{merchantLabel}</div>
                      <div className="text-[11px] truncate" style={{ color: 'var(--text-secondary)' }}>
                        {tx.posted_date} · {tx.account_name ?? 'Account'}
                      </div>
                    </div>
                    <div className="font-semibold tabular-nums whitespace-nowrap">
                      {privacyMode ? '$•••' : formatMinorMoney(tx.amount_minor)}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label={`Mobile category for ${merchantLabel}`}
                      value={tx.category_id ?? ''}
                      disabled={patchTx.isPending}
                      onChange={(e) =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { category_id: e.target.value || null },
                        })
                      }
                      className="flex-1 min-w-[120px] min-h-[40px] rounded border px-2 py-1 text-xs bg-transparent"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      <option value="">Uncategorized</option>
                      {categories.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    <label className="inline-flex items-center gap-1.5 min-h-[40px] px-2 rounded border cursor-pointer" style={{ borderColor: 'var(--border-subtle)' }}>
                      <input
                        type="checkbox"
                        checked={tx.is_excluded_from_cashflow}
                        disabled={patchTx.isPending}
                        onChange={() =>
                          patchTx.mutate({
                            id: tx.id,
                            body: { is_excluded_from_cashflow: !tx.is_excluded_from_cashflow },
                          })
                        }
                        className="cursor-pointer"
                      />
                      <span style={{ color: 'var(--text-secondary)' }}>Exclude</span>
                    </label>
                    <button
                      type="button"
                      disabled={patchTx.isPending}
                      onClick={() =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { is_internal_transfer: !tx.is_internal_transfer },
                        })
                      }
                      className="min-h-[40px] rounded-full px-2.5 py-1 text-[11px] font-medium border cursor-pointer whitespace-nowrap"
                      style={{
                        borderColor: tx.is_internal_transfer
                          ? 'var(--brand-primary)'
                          : 'var(--border-subtle)',
                        backgroundColor: tx.is_internal_transfer
                          ? 'var(--brand-subtle)'
                          : 'transparent',
                        color: tx.is_internal_transfer
                          ? 'var(--brand-primary)'
                          : 'var(--text-secondary)',
                      }}
                    >
                      {tx.is_internal_transfer ? 'Own Transfer' : 'External'}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="hidden sm:block overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
          <table className="w-full text-xs tabular-nums">
            <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
              <tr>
                <th className="text-left px-2.5 py-1.5 font-medium">Date</th>
                <th className="text-left px-2.5 py-1.5 font-medium">Merchant</th>
                <th className="text-left px-2.5 py-1.5 font-medium">Account</th>
                <th className="text-right px-2.5 py-1.5 font-medium">Amount</th>
                <th className="text-left px-2.5 py-1.5 font-medium">Category</th>
                <th className="text-center px-2.5 py-1.5 font-medium">Exclude</th>
                <th className="text-center px-2.5 py-1.5 font-medium">Transfer</th>
              </tr>
            </thead>
            <tbody>
              {items.map((tx) => (
                <tr key={tx.id} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <td className="px-2.5 py-1.5 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                    {tx.posted_date}
                  </td>
                  <td className="px-2.5 py-1.5 font-medium max-w-[180px] truncate">
                    {tx.merchant_normalized || tx.description_raw}
                  </td>
                  <td className="px-2.5 py-1.5 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                    {tx.account_name ?? 'Account'}
                  </td>
                  <td className="px-2.5 py-1.5 text-right font-semibold whitespace-nowrap">
                    {privacyMode ? '$•••' : formatMinorMoney(tx.amount_minor)}
                  </td>
                  <td className="px-2.5 py-1.5">
                    <select
                      aria-label={`Category for ${tx.merchant_normalized || tx.description_raw}`}
                      data-testid={`inspector-cat-${tx.id}`}
                      value={tx.category_id ?? ''}
                      disabled={patchTx.isPending}
                      onChange={(e) =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { category_id: e.target.value || null },
                        })
                      }
                      className="rounded border px-1.5 py-0.5 text-xs bg-transparent"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      <option value="">Uncategorized</option>
                      {categories.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-2.5 py-1.5 text-center">
                    <input
                      type="checkbox"
                      aria-label={`Exclude ${tx.merchant_normalized || tx.description_raw}`}
                      data-testid={`inspector-exclude-${tx.id}`}
                      checked={tx.is_excluded_from_cashflow}
                      disabled={patchTx.isPending}
                      onChange={() =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { is_excluded_from_cashflow: !tx.is_excluded_from_cashflow },
                        })
                      }
                      className="cursor-pointer"
                    />
                  </td>
                  <td className="px-2.5 py-1.5 text-center">
                    <button
                      type="button"
                      aria-label={`Transfer ${tx.merchant_normalized || tx.description_raw}`}
                      data-testid={`inspector-transfer-${tx.id}`}
                      disabled={patchTx.isPending}
                      onClick={() =>
                        patchTx.mutate({
                          id: tx.id,
                          body: { is_internal_transfer: !tx.is_internal_transfer },
                        })
                      }
                      className="rounded-full px-2 py-0.5 text-[11px] font-medium border cursor-pointer whitespace-nowrap"
                      style={{
                        borderColor: tx.is_internal_transfer
                          ? 'var(--brand-primary)'
                          : 'var(--border-subtle)',
                        backgroundColor: tx.is_internal_transfer
                          ? 'var(--brand-subtle)'
                          : 'transparent',
                        color: tx.is_internal_transfer
                          ? 'var(--brand-primary)'
                          : 'var(--text-secondary)',
                      }}
                    >
                      {tx.is_internal_transfer ? 'Own Transfer' : 'External'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        </>
      )}
    </div>
  );
}
