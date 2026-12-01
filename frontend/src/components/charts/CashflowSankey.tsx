import { memo, useContext, useEffect, useMemo, useState } from 'react';
import { sankey as d3Sankey, sankeyLinkHorizontal } from 'd3-sankey';
import {
  QueryClientContext,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import { Table, X, FileText, SlidersHorizontal } from 'lucide-react';
import {
  CategoriesListSchema,
  TransactionsListSchema,
  type CashflowSummary,
  type SankeyNodeDTO,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../layout/AppShell';
import { SensitiveValue } from '../ui/SensitiveValue';
import { apiRequest } from '../../lib/api-client';
import { useUiStore } from '../../stores/ui-store';
import { formatMinorMoney } from '../../lib/money';

interface CashflowSankeyProps {
  summary: CashflowSummary;
  scope?: ViewScope | undefined;
  includeTransfers?: boolean | undefined;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}

type ViewMode = 'groups' | 'all' | 'accounts' | 'table';

interface SankeyNodeDatum {
  id: string;
  name: string;
  color: string;
  level: number;
  isDrillable: boolean;
  pctOfIncomeBps: number | null;
  raw?: SankeyNodeDTO;
  index?: number;
  x0?: number;
  x1?: number;
}

interface SankeyLinkDatum {
  source: number;
  target: number;
  value: number;
  flowType?: string | null;
}

const FLOW_TYPE_LABELS: Record<string, { label: string; color: string }> = {
  income: { label: 'Income', color: '#10B981' },
  own_transfer: { label: 'Own Transfer', color: '#3B82F6' },
  investment: { label: 'Investment', color: '#8B5CF6' },
  external_payment: { label: 'External Payment', color: '#EA580C' },
  retained: { label: 'Retained', color: '#64748B' },
};

const PROVENANCE_META: Record<string, { label: string; color: string; bg: string }> = {
  transactions: {
    label: 'Transactions',
    color: 'var(--text-secondary)',
    bg: 'var(--bg-surface-subtle)',
  },
  model_ytd: {
    label: 'Model / YTD',
    color: 'var(--brand-primary)',
    bg: 'var(--brand-subtle)',
  },
  model: {
    label: 'Model',
    color: 'var(--brand-primary)',
    bg: 'var(--brand-subtle)',
  },
  statement: {
    label: 'Statement',
    color: 'var(--text-secondary)',
    bg: 'var(--bg-surface-subtle)',
  },
  paystub: {
    label: 'Paystub',
    color: 'var(--text-secondary)',
    bg: 'var(--bg-surface-subtle)',
  },
};

const MODEL_SOURCE_LABELS: Record<string, string> = {
  payroll_pretax: '401(k) Pre-Tax',
  payroll_aftertax: 'Mega Backdoor',
  employer_match: 'Employer Match',
  payroll_rsu: 'RSU / Equity Vest',
  post_tax_surplus: 'Post-Tax Surplus',
};

function getProvenanceMeta(provenance?: string | null): { label: string; color: string; bg: string } | null {
  if (!provenance) return null;
  return (
    PROVENANCE_META[provenance] ?? {
      label: provenance,
      color: 'var(--text-secondary)',
      bg: 'var(--bg-surface-subtle)',
    }
  );
}

function isModelProvenanceNode(node: SankeyNodeDTO): boolean {
  return (
    node.provenance === 'model' ||
    node.provenance === 'model_ytd' ||
    (Array.isArray(node.model_items) && node.model_items.length > 0)
  );
}

function formatPct(bps: number | null | undefined): string | null {
  if (bps === null || bps === undefined || !Number.isFinite(bps)) return null;
  return `${(bps / 100).toFixed(1)}%`;
}

function buildSankeyGraph(nodes: SankeyNodeDatum[], links: SankeyLinkDatum[]) {
  const distinctLevels = Array.from(new Set(nodes.map((n) => n.level ?? 0))).sort((a, b) => a - b);
  const levelMap = new Map(distinctLevels.map((lvl, idx) => [lvl, idx]));
  const normalizedNodes = nodes.map((n) => ({
    ...n,
    level: levelMap.get(n.level ?? 0) ?? 0,
  }));

  const countsByCol = new Map<number, number>();
  for (const n of normalizedNodes) {
    countsByCol.set(n.level, (countsByCol.get(n.level) ?? 0) + 1);
  }
  const maxPerCol = Math.max(1, ...countsByCol.values());
  const svgHeight = Math.max(380, Math.min(760, maxPerCol * 54 + 64));

  const generator = d3Sankey<SankeyNodeDatum, SankeyLinkDatum>()
    .nodeWidth(12)
    .nodePadding(20)
    .nodeAlign((node, n) => Math.min(Math.max(0, node.level ?? 0), Math.max(0, n - 1)))
    .extent([
      [20, 20],
      [800, svgHeight - 20],
    ]);

  const graph = generator({
    nodes: normalizedNodes,
    links: links.map((l) => ({ ...l })),
  });
  return { ...graph, svgHeight };
}

function ProvenanceBadge({ provenance }: { provenance?: string | null | undefined }) {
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

function SankeyInspectorHeader({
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
            {formatPct(node.pct_of_income_bps)} of income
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

function SankeyModelInspectorBody({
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

function SankeyModelInspector({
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

interface SankeyTransactionInspectorProps {
  node: SankeyNodeDTO;
  summary: CashflowSummary;
  scope: ViewScope;
  includeTransfers?: boolean | undefined;
  onClose: () => void;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}

function SankeyTransactionInspector({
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
        <div className="overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}>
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
      )}
    </div>
  );
}

function CashflowSankeyImpl({
  summary,
  scope = 'household',
  includeTransfers,
  onNavigate,
}: CashflowSankeyProps) {
  const queryClient = useContext(QueryClientContext);
  const [viewMode, setViewMode] = useState<ViewMode>('groups');
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [hoveredNodeIdx, setHoveredNodeIdx] = useState<number | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [inspectedNodeId, setInspectedNodeId] = useState<string | null>(null);
  const [zoomedNodeId, setZoomedNodeId] = useState<string | null>(null);
  const [zoomHistory, setZoomHistory] = useState<string[]>([]);
  const [zoomScale, setZoomScale] = useState<number>(1);
  const [panOffset, setPanOffset] = useState<{ x: number; y: number }>({ x: 0, y: 0 });
  const [dragStart, setDragStart] = useState<{ clientX: number; clientY: number; panX: number; panY: number } | null>(null);
  const privacyMode = useUiStore((s) => s.privacyMode);

  useEffect(() => {
    setSelectedNodeId(null);
    setInspectedNodeId(null);
    setZoomedNodeId(null);
    setZoomHistory([]);
    setHoveredIdx(null);
    setHoveredNodeIdx(null);
  }, [summary.month, summary.period_start, summary.period_end, summary.data_source]);

  const incomeMinor = Math.max(0, summary.income_minor);
  const hubIncomeMinor = Math.max(1, summary.income_total_minor ?? summary.income_minor ?? 0);
  const expenses = summary.by_category.filter((c) => c.amount_minor < 0);
  const netSavings = Math.max(0, summary.net_cashflow_minor);

  const hasAccountFlow =
    (summary.account_flow_nodes?.length ?? 0) > 0 &&
    (summary.account_flow_links?.length ?? 0) > 0;

  const zoomIntoNode = (nodeId: string) => {
    setZoomHistory((prev) =>
      zoomedNodeId && zoomedNodeId !== nodeId ? [...prev, zoomedNodeId] : prev,
    );
    setZoomedNodeId(nodeId);
  };

  const zoomOutNode = () => {
    if (zoomHistory.length > 0) {
      const prev = zoomHistory[zoomHistory.length - 1] ?? null;
      setZoomHistory((h) => h.slice(0, -1));
      setZoomedNodeId(prev);
    } else {
      setZoomedNodeId(null);
    }
  };

  const { drillableIds, selectedNodeLabel, inspectedNode, zoomedNodeLabel } = useMemo(() => {
    const rawNodes =
      viewMode === 'accounts'
        ? summary.account_flow_nodes ?? []
        : summary.sankey_nodes ?? [];
    const rawLinks =
      viewMode === 'accounts'
        ? summary.account_flow_links ?? []
        : summary.sankey_links ?? [];
    const nodeById = new Map(rawNodes.map((n) => [n.id, n]));
    const drillable = new Set<string>();
    if (viewMode !== 'accounts') {
      for (const l of rawLinks) {
        if (l.amount_minor <= 0) continue;
        const src = nodeById.get(l.source);
        const tgt = nodeById.get(l.target);
        if (src && tgt && src.level >= 2 && tgt.level === src.level + 1) {
          drillable.add(src.id);
        }
      }
      for (const n of rawNodes) {
        if (isModelProvenanceNode(n)) {
          drillable.add(n.id);
        }
      }
    }
    const selLabel =
      viewMode !== 'accounts' && selectedNodeId
        ? nodeById.get(selectedNodeId)?.label ?? null
        : null;
    const inspNode = inspectedNodeId ? nodeById.get(inspectedNodeId) ?? null : null;
    const zLabel = zoomedNodeId ? nodeById.get(zoomedNodeId)?.label ?? null : null;
    return {
      drillableIds: drillable,
      selectedNodeLabel: selLabel,
      inspectedNode: inspNode,
      zoomedNodeLabel: zLabel,
    };
  }, [
    viewMode,
    summary.sankey_nodes,
    summary.sankey_links,
    summary.account_flow_nodes,
    summary.account_flow_links,
    selectedNodeId,
    inspectedNodeId,
    zoomedNodeId,
  ]);

  const layout = useMemo(() => {
    if (
      viewMode === 'accounts' &&
      summary.account_flow_nodes &&
      summary.account_flow_nodes.length > 0 &&
      summary.account_flow_links &&
      summary.account_flow_links.length > 0
    ) {
      let rawNodes = summary.account_flow_nodes;
      let rawLinks = summary.account_flow_links;
      if (zoomedNodeId) {
        const subLinks = rawLinks.filter(
          (l) => l.amount_minor > 0 && (l.source === zoomedNodeId || l.target === zoomedNodeId),
        );
        const subIds = new Set<string>([zoomedNodeId]);
        for (const l of subLinks) {
          subIds.add(l.source);
          subIds.add(l.target);
        }
        rawNodes = rawNodes.filter((n) => subIds.has(n.id));
        rawLinks = subLinks;
      }
      const safeDenom = Math.max(
        1,
        hubIncomeMinor,
        rawNodes.reduce((m, n) => Math.max(m, n.amount_minor), 0),
      );
      const idToIndex = new Map<string, number>();
      const nodes: SankeyNodeDatum[] = rawNodes.map((n, idx) => {
        idToIndex.set(n.id, idx);
        const computedBps =
          n.pct_of_income_bps ??
          (safeDenom > 0 ? Math.round((n.amount_minor / safeDenom) * 10000) : null);
        return {
          id: n.id,
          name: n.label,
          color: n.color,
          level: n.level,
          isDrillable: false,
          pctOfIncomeBps: computedBps,
          raw: n,
        };
      });
      const links: SankeyLinkDatum[] = [];
      for (const l of rawLinks) {
        if (l.amount_minor <= 0) continue;
        const sIdx = idToIndex.get(l.source);
        const tIdx = idToIndex.get(l.target);
        if (sIdx !== undefined && tIdx !== undefined && sIdx !== tIdx) {
          links.push({
            source: sIdx,
            target: tIdx,
            value: l.amount_minor,
            flowType: l.flow_type ?? null,
          });
        }
      }
      if (links.length > 0) {
        try {
          return buildSankeyGraph(nodes, links);
        } catch {
          return null;
        }
      }
    }

    if (
      summary.sankey_nodes &&
      summary.sankey_nodes.length > 0 &&
      summary.sankey_links &&
      summary.sankey_links.length > 0
    ) {
      let rawNodes = summary.sankey_nodes;
      let rawLinks = summary.sankey_links;
      const nodeById = new Map(rawNodes.map((n) => [n.id, n]));

      if (zoomedNodeId && nodeById.has(zoomedNodeId)) {
        const subLinks = rawLinks.filter(
          (l) => l.amount_minor > 0 && (l.source === zoomedNodeId || l.target === zoomedNodeId),
        );
        const subIds = new Set<string>([zoomedNodeId]);
        for (const l of subLinks) {
          subIds.add(l.source);
          subIds.add(l.target);
        }
        rawNodes = rawNodes.filter((n) => subIds.has(n.id));
        rawLinks = subLinks;
      }

      const visibleChildIds = new Set<string>();
      if (zoomedNodeId) {
        for (const n of rawNodes) {
          visibleChildIds.add(n.id);
        }
      } else if (viewMode === 'all') {
        for (const n of rawNodes) {
          if (n.level >= 3 && n.level <= 4) visibleChildIds.add(n.id);
        }
      } else if (selectedNodeId) {
        const expandChildrenOf = (parentId: string) => {
          const parentNode = nodeById.get(parentId);
          if (!parentNode) return;
          for (const l of rawLinks) {
            if (l.source === parentId && l.amount_minor > 0) {
              const tgt = nodeById.get(l.target);
              if (tgt && tgt.level === parentNode.level + 1) {
                visibleChildIds.add(tgt.id);
              }
            }
          }
        };

        expandChildrenOf(selectedNodeId);

        // Keep ancestor-expanded sibling chains visible when drilling into Level 3+
        let currId: string | null = selectedNodeId;
        const visited = new Set<string>();
        while (currId && !visited.has(currId)) {
          visited.add(currId);
          const parentLink = rawLinks.find((l) => {
            if (l.target !== currId || l.amount_minor <= 0) return false;
            const src = nodeById.get(l.source);
            return src !== undefined && src.level >= 2;
          });
          if (!parentLink) break;
          expandChildrenOf(parentLink.source);
          currId = parentLink.source;
        }
      }

      const safeDenom = Math.max(
        1,
        hubIncomeMinor,
        rawNodes.reduce((m, n) => Math.max(m, n.amount_minor), 0),
      );
      const filteredRawNodes = zoomedNodeId
        ? rawNodes
        : rawNodes.filter((n) => n.level <= 2 || visibleChildIds.has(n.id));
      const idToIndex = new Map<string, number>();
      const nodes: SankeyNodeDatum[] = filteredRawNodes.map((n, idx) => {
        idToIndex.set(n.id, idx);
        const computedBps =
          n.pct_of_income_bps ??
          (safeDenom > 0 ? Math.round((n.amount_minor / safeDenom) * 10000) : null);
        return {
          id: n.id,
          name: n.label,
          color: n.color,
          level: n.level,
          isDrillable: drillableIds.has(n.id),
          pctOfIncomeBps: computedBps,
          raw: n,
        };
      });

      const links: SankeyLinkDatum[] = [];
      for (const l of rawLinks) {
        if (l.amount_minor <= 0) continue;
        const sIdx = idToIndex.get(l.source);
        const tIdx = idToIndex.get(l.target);
        if (sIdx !== undefined && tIdx !== undefined) {
          links.push({
            source: sIdx,
            target: tIdx,
            value: l.amount_minor,
            flowType: l.flow_type ?? null,
          });
        }
      }

      if (links.length > 0) {
        try {
          return buildSankeyGraph(nodes, links);
        } catch {
          return null;
        }
      }
    }

    if (incomeMinor <= 0 && expenses.length === 0) return null;

    const nodes: SankeyNodeDatum[] = [
      { id: 'income', name: 'Income', color: '#10B981', level: 0, isDrillable: false, pctOfIncomeBps: 10000 },
      { id: 'inflow', name: 'Total Inflow', color: '#059669', level: 1, isDrillable: false, pctOfIncomeBps: 10000 },
    ];
    const links: SankeyLinkDatum[] = [];

    const totalOutflow =
      expenses.reduce((acc, e) => acc + Math.abs(e.amount_minor), 0) + netSavings;
    const inflowVal = Math.max(incomeMinor, totalOutflow, 100);
    links.push({ source: 0, target: 1, value: inflowVal });

    expenses.slice(0, 7).forEach((cat, idx) => {
      const val = Math.abs(cat.amount_minor);
      if (val <= 0) return;
      const targetIdx = nodes.length;
      nodes.push({
        id: `cat-${idx}`,
        name: cat.category_name,
        color: idx % 2 === 0 ? '#F97316' : '#8B5CF6',
        level: 2,
        isDrillable: false,
        pctOfIncomeBps: Math.round((val / Math.max(1, inflowVal)) * 10000),
      });
      links.push({ source: 1, target: targetIdx, value: val });
    });

    if (netSavings > 0) {
      const targetIdx = nodes.length;
      nodes.push({
        id: 'net-savings',
        name: 'Net Savings',
        color: '#2563EB',
        level: 2,
        isDrillable: false,
        pctOfIncomeBps: Math.round((netSavings / Math.max(1, inflowVal)) * 10000),
      });
      links.push({ source: 1, target: targetIdx, value: netSavings });
    }

    if (links.length <= 1) return null;

    return buildSankeyGraph(nodes, links);
  }, [
    incomeMinor,
    hubIncomeMinor,
    expenses,
    netSavings,
    summary.sankey_nodes,
    summary.sankey_links,
    summary.account_flow_nodes,
    summary.account_flow_links,
    selectedNodeId,
    zoomedNodeId,
    drillableIds,
    viewMode,
  ]);

  if (!layout) {
    return (
      <div
        className="h-[240px] flex items-center justify-center rounded-xl border border-dashed text-sm"
        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
      >
        No cashflow transactions recorded for {summary.month} yet.
      </div>
    );
  }

  const linkPath = sankeyLinkHorizontal();
  const hoveredLink = hoveredIdx !== null ? layout.links[hoveredIdx] : undefined;
  const hoveredSourceObj =
    hoveredLink && typeof hoveredLink.source === 'object' && hoveredLink.source !== null
      ? (hoveredLink.source as unknown as SankeyNodeDatum)
      : undefined;
  const hoveredTargetObj =
    hoveredLink && typeof hoveredLink.target === 'object' && hoveredLink.target !== null
      ? (hoveredLink.target as unknown as SankeyNodeDatum)
      : undefined;
  const hoveredSource = hoveredSourceObj?.name ?? '';
  const hoveredTarget = hoveredTargetObj?.name ?? '';
  const hoveredLinkPct = hoveredLink
    ? formatPct(Math.round((hoveredLink.value / hubIncomeMinor) * 10000))
    : null;
  const hoveredLinkProvenance =
    hoveredTargetObj?.raw?.provenance ??
    hoveredSourceObj?.raw?.provenance ??
    (summary.data_source === 'plan' ? 'model' : null);
  const hoveredNode = hoveredNodeIdx !== null ? layout.nodes[hoveredNodeIdx] : undefined;
  const hoveredNodePct = hoveredNode ? formatPct(hoveredNode.pctOfIncomeBps) : null;

  const isLinkConnectedToHoveredNode = (link: { source: unknown; target: unknown }) => {
    if (hoveredNodeIdx === null) return true;
    const sIdx =
      typeof link.source === 'object' && link.source !== null
        ? (link.source as { index?: number }).index
        : link.source;
    const tIdx =
      typeof link.target === 'object' && link.target !== null
        ? (link.target as { index?: number }).index
        : link.target;
    return sIdx === hoveredNodeIdx || tIdx === hoveredNodeIdx;
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div
          data-testid="sankey-status-strip"
          className="h-9 flex items-center overflow-hidden min-w-0 flex-1 text-xs font-medium tabular-nums gap-2"
          style={{ color: 'var(--text-secondary)' }}
        >
          {hoveredLink ? (
            <span
              data-testid="sankey-hover-tooltip"
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] truncate max-w-full"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <span className="truncate">{hoveredSource}</span>
              <span style={{ color: 'var(--text-muted)' }}>→</span>
              <span className="truncate">{hoveredTarget}</span>
              <span style={{ color: 'var(--text-muted)' }}>·</span>
              <span className="font-semibold shrink-0">
                {privacyMode
                  ? '$•••'
                  : formatMinorMoney(hoveredLink.value, 'USD', { showCents: false })}
              </span>
              {hoveredLinkPct && (
                <span className="shrink-0" style={{ color: 'var(--text-secondary)' }}>
                  ({hoveredLinkPct} of income)
                </span>
              )}
              {hoveredLink.flowType && FLOW_TYPE_LABELS[hoveredLink.flowType] && (
                <span
                  className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold shrink-0"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    color: FLOW_TYPE_LABELS[hoveredLink.flowType]?.color,
                  }}
                >
                  {FLOW_TYPE_LABELS[hoveredLink.flowType]?.label}
                </span>
              )}
              <ProvenanceBadge provenance={hoveredLinkProvenance} />
            </span>
          ) : hoveredNode ? (
            <span
              data-testid="sankey-node-tooltip"
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] truncate max-w-full"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <span
                className="h-2 w-2 rounded-full shrink-0"
                style={{ backgroundColor: hoveredNode.color }}
              />
              <span className="truncate">{hoveredNode.name}</span>
              <span style={{ color: 'var(--text-muted)' }}>·</span>
              <span className="font-semibold shrink-0">
                {privacyMode
                  ? '$•••'
                  : formatMinorMoney(hoveredNode.value ?? 0, 'USD', { showCents: false })}
              </span>
              {hoveredNodePct && (
                <span className="shrink-0" style={{ color: 'var(--text-secondary)' }}>
                  ({hoveredNodePct} of income)
                </span>
              )}
              <ProvenanceBadge provenance={hoveredNode.raw?.provenance} />
            </span>
          ) : selectedNodeLabel || inspectedNode || zoomedNodeLabel ? (
            <div className="flex items-center gap-1.5 min-w-0 overflow-hidden">
              <span className="text-[11px] shrink-0" style={{ color: 'var(--text-muted)' }}>
                All Cash Flow
              </span>
              {zoomedNodeLabel && (
                <>
                  <span style={{ color: 'var(--text-muted)' }}>›</span>
                  <span className="text-[11px] font-semibold truncate">{zoomedNodeLabel}</span>
                </>
              )}
              {selectedNodeLabel && selectedNodeLabel !== zoomedNodeLabel && (
                <>
                  <span style={{ color: 'var(--text-muted)' }}>›</span>
                  <span className="text-[11px] font-medium truncate">{selectedNodeLabel}</span>
                </>
              )}
              {inspectedNode &&
                inspectedNode.id !== selectedNodeId &&
                inspectedNode.id !== zoomedNodeId && (
                  <>
                    <span style={{ color: 'var(--text-muted)' }}>›</span>
                    <span className="text-[11px] font-medium truncate">{inspectedNode.label}</span>
                  </>
                )}
              {inspectedNode && zoomedNodeId !== inspectedNode.id && (
                <button
                  type="button"
                  data-testid="sankey-zoom-component"
                  onClick={() => zoomIntoNode(inspectedNode.id)}
                  className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium cursor-pointer shrink-0"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  Zoom in
                </button>
              )}
              {zoomedNodeId && (
                <button
                  type="button"
                  data-testid="sankey-zoom-out"
                  onClick={zoomOutNode}
                  className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium cursor-pointer shrink-0"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-primary)',
                  }}
                >
                  ← Zoom Out
                </button>
              )}
              <button
                type="button"
                data-testid="sankey-drilldown-reset"
                onClick={() => {
                  setSelectedNodeId(null);
                  setInspectedNodeId(null);
                  setZoomedNodeId(null);
                  setZoomHistory([]);
                }}
                className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium cursor-pointer ml-1 shrink-0"
                style={{
                  borderColor: 'var(--brand-primary)',
                  backgroundColor: 'var(--brand-subtle)',
                  color: 'var(--brand-primary)',
                }}
              >
                <span>
                  {selectedNodeLabel
                    ? `Viewing ${selectedNodeLabel} breakdown`
                    : zoomedNodeLabel
                      ? `Zoomed: ${zoomedNodeLabel}`
                      : `Inspecting ${inspectedNode?.label}`}
                </span>
                <span>·</span>
                <span className="underline">Reset</span>
              </button>
            </div>
          ) : drillableIds.size > 0 ? (
            <span className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
              <span>Click any category to drill down</span>
              <span className="hidden sm:inline"> · Double-click any node to zoom</span>
            </span>
          ) : null}
        </div>

        <div className="flex items-center gap-2 shrink-0 flex-wrap">
          {viewMode !== 'table' && (
            <div
              className="inline-flex items-center rounded-lg border p-0.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <button
                type="button"
                data-testid="sankey-canvas-zoom-out"
                aria-label="Zoom out canvas"
                onClick={() =>
                  setZoomScale((z) => Math.max(0.75, Number((z - 0.25).toFixed(2))))
                }
                className="px-1.5 py-0.5 rounded-md font-medium cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
              >
                −
              </button>
              <button
                type="button"
                data-testid="sankey-canvas-zoom-reset"
                onClick={() => {
                  setZoomScale(1);
                  setPanOffset({ x: 0, y: 0 });
                }}
                className="px-1.5 py-0.5 rounded-md font-medium tabular-nums cursor-pointer"
                style={{ color: 'var(--text-primary)' }}
              >
                {Math.round(zoomScale * 100)}%
              </button>
              <button
                type="button"
                data-testid="sankey-canvas-zoom-in"
                aria-label="Zoom in canvas"
                onClick={() =>
                  setZoomScale((z) => Math.min(2.5, Number((z + 0.25).toFixed(2))))
                }
                className="px-1.5 py-0.5 rounded-md font-medium cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
              >
                +
              </button>
            </div>
          )}

          <div
            className="inline-flex items-center rounded-lg border p-0.5 text-xs"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
          <button
            type="button"
            data-testid="sankey-mode-groups"
            onClick={() => {
              setViewMode('groups');
              setInspectedNodeId(null);
            }}
            className="px-2 py-0.5 rounded-md font-medium cursor-pointer"
            style={{
              backgroundColor: viewMode === 'groups' ? 'var(--bg-surface)' : 'transparent',
              color: viewMode === 'groups' ? 'var(--text-primary)' : 'var(--text-secondary)',
            }}
          >
            Groups
          </button>
          <button
            type="button"
            data-testid="sankey-mode-all"
            onClick={() => {
              setViewMode('all');
              setInspectedNodeId(null);
            }}
            className="px-2 py-0.5 rounded-md font-medium cursor-pointer"
            style={{
              backgroundColor: viewMode === 'all' ? 'var(--bg-surface)' : 'transparent',
              color: viewMode === 'all' ? 'var(--text-primary)' : 'var(--text-secondary)',
            }}
          >
            All Categories
          </button>
          {hasAccountFlow && (
            <button
              type="button"
              data-testid="sankey-mode-accounts"
              onClick={() => {
                setViewMode('accounts');
                setSelectedNodeId(null);
                setInspectedNodeId(null);
              }}
              className="px-2 py-0.5 rounded-md font-medium cursor-pointer"
              style={{
                backgroundColor: viewMode === 'accounts' ? 'var(--bg-surface)' : 'transparent',
                color: viewMode === 'accounts' ? 'var(--text-primary)' : 'var(--text-secondary)',
              }}
            >
              Account Flow
            </button>
          )}
          <button
            type="button"
            data-testid="sankey-mode-table"
            onClick={() => setViewMode((m) => (m === 'table' ? 'groups' : 'table'))}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-medium cursor-pointer"
            style={{
              backgroundColor: viewMode === 'table' ? 'var(--bg-surface)' : 'transparent',
              color: viewMode === 'table' ? 'var(--text-primary)' : 'var(--text-secondary)',
            }}
          >
            <Table className="h-3 w-3" />
            <span>Table</span>
          </button>
          </div>
        </div>
      </div>

      {viewMode === 'accounts' && (
        <div
          data-testid="account-flow-legend"
          className="flex flex-wrap items-center gap-4 text-[11px] px-1"
          style={{ color: 'var(--text-secondary)' }}
        >
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#10B981' }} />
            <span>Income</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              className="w-4 border-t-2 border-dashed"
              style={{ borderColor: '#3B82F6' }}
            />
            <span>Own-Account Transfer</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#8B5CF6' }} />
            <span>Investment Flow</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#EA580C' }} />
            <span>External Payment</span>
          </span>
        </div>
      )}

      {viewMode === 'table' ? (
        <table className="w-full text-xs tabular-nums">
          <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
            <tr>
              <th className="text-left px-3 py-2 font-medium">From</th>
              <th className="text-left px-3 py-2 font-medium">To</th>
              <th className="text-left px-3 py-2 font-medium">Source</th>
              <th className="text-right px-3 py-2 font-medium">Amount</th>
            </tr>
          </thead>
          <tbody>
            {layout.links.map((l, idx) => {
              const sourceNode = l.source as unknown as SankeyNodeDatum | number;
              const targetNode = l.target as unknown as SankeyNodeDatum | number;
              const sourceObj =
                typeof sourceNode === 'object' && sourceNode !== null ? sourceNode : null;
              const targetObj =
                typeof targetNode === 'object' && targetNode !== null ? targetNode : null;
              const sourceName = sourceObj?.name ?? '';
              const targetName = targetObj?.name ?? '';
              const linkProvenance =
                targetObj?.raw?.provenance ??
                sourceObj?.raw?.provenance ??
                (summary.data_source === 'plan' ? 'model' : null);
              return (
                <tr key={idx} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <td className="px-3 py-1.5">{sourceName}</td>
                  <td className="px-3 py-1.5">{targetName}</td>
                  <td className="px-3 py-1.5">
                    {linkProvenance ? (
                      <ProvenanceBadge provenance={linkProvenance} />
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>—</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-right">
                    {privacyMode ? '$•••,•••' : formatMinorMoney(l.value)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <div
          role="img"
          aria-label={
            privacyMode
              ? 'Cashflow Sankey diagram (amounts hidden)'
              : `Cashflow Sankey diagram for ${summary.month}`
          }
          className="w-full overflow-x-auto select-none"
        >
          {(() => {
            const baseW = 820;
            const baseH = layout.svgHeight;
            const vbW = baseW / zoomScale;
            const vbH = baseH / zoomScale;
            const maxPanX = Math.max(0, (baseW - vbW) / 2);
            const maxPanY = Math.max(0, (baseH - vbH) / 2);
            const vbX = Math.max(0, Math.min(baseW - vbW, maxPanX + panOffset.x));
            const vbY = Math.max(0, Math.min(baseH - vbH, maxPanY + panOffset.y));
            const sanitizeGradId = (s: string, t: string, idx: number) =>
              `sankey-grad-${s.replace(/[^a-zA-Z0-9_-]/g, '_')}-${t.replace(/[^a-zA-Z0-9_-]/g, '_')}-${idx}`;

            return (
              <svg
                viewBox={`${vbX} ${vbY} ${vbW} ${vbH}`}
                style={{ height: `${baseH}px` }}
                className={`w-full ${zoomScale > 1 ? 'cursor-grab active:cursor-grabbing' : ''}`}
                onPointerDown={(e) => {
                  if (zoomScale <= 1) return;
                  setDragStart({
                    clientX: e.clientX,
                    clientY: e.clientY,
                    panX: panOffset.x,
                    panY: panOffset.y,
                  });
                }}
                onPointerMove={(e) => {
                  if (!dragStart) return;
                  const dx = (dragStart.clientX - e.clientX) / zoomScale;
                  const dy = (dragStart.clientY - e.clientY) / zoomScale;
                  setPanOffset({
                    x: Math.max(-maxPanX, Math.min(maxPanX, dragStart.panX + dx)),
                    y: Math.max(-maxPanY, Math.min(maxPanY, dragStart.panY + dy)),
                  });
                }}
                onPointerUp={() => setDragStart(null)}
                onPointerLeave={() => setDragStart(null)}
              >
                <defs>
                  {layout.links.map((link, idx) => {
                    const sNode = link.source as unknown as SankeyNodeDatum;
                    const tNode = link.target as unknown as SankeyNodeDatum;
                    const ft = link.flowType;
                    const startColor =
                      ft === 'own_transfer'
                        ? '#3B82F6'
                        : ft === 'external_payment'
                          ? '#EA580C'
                          : ft === 'investment'
                            ? '#8B5CF6'
                            : sNode.color ?? '#10B981';
                    const endColor =
                      ft === 'own_transfer'
                        ? '#60A5FA'
                        : ft === 'external_payment'
                          ? '#F97316'
                          : ft === 'investment'
                            ? '#A78BFA'
                            : tNode.color ?? '#2563EB';
                    const gradId = sanitizeGradId(sNode.id, tNode.id, idx);
                    return (
                      <linearGradient
                        key={gradId}
                        id={gradId}
                        gradientUnits="userSpaceOnUse"
                        x1={sNode.x1 ?? 0}
                        y1={link.y0 ?? 0}
                        x2={tNode.x0 ?? 800}
                        y2={link.y1 ?? 0}
                      >
                        <stop offset="0%" stopColor={startColor} stopOpacity={0.44} />
                        <stop offset="100%" stopColor={endColor} stopOpacity={0.3} />
                      </linearGradient>
                    );
                  })}
                </defs>
                <g fill="none">
                  {layout.links.map((link, idx) => {
                    const sNode = link.source as unknown as SankeyNodeDatum;
                    const tNode = link.target as unknown as SankeyNodeDatum;
                    const gradId = sanitizeGradId(sNode.id, tNode.id, idx);
                    const d = linkPath(link) ?? '';
                    const dimmedByLink = hoveredIdx !== null && hoveredIdx !== idx;
                    const dimmedByNode = !isLinkConnectedToHoveredNode(link);
                    const isDimmed = dimmedByLink || dimmedByNode;
                    const isOwnTransfer = link.flowType === 'own_transfer';
                    return (
                      <path
                        key={gradId}
                        d={d}
                        stroke={`url(#${gradId})`}
                        strokeOpacity={isDimmed ? 0.18 : 1}
                        strokeWidth={Math.max(2, link.width ?? 2)}
                        strokeDasharray={isOwnTransfer ? '6 3' : undefined}
                        onMouseEnter={() => setHoveredIdx(idx)}
                        onMouseLeave={() => setHoveredIdx(null)}
                        className="transition-opacity cursor-pointer"
                      />
                    );
                  })}
                </g>
                <g>
                  {layout.nodes.map((node, idx) => {
                    const x0 = node.x0 ?? 0;
                    const x1 = node.x1 ?? 0;
                    const y0 = node.y0 ?? 0;
                    const y1 = node.y1 ?? 0;
                    const isRight = x0 >= 410;
                    const labelX = isRight ? x0 - 8 : x1 + 8;
                    const midY = (y0 + y1) / 2;
                    const pctStr = formatPct(node.pctOfIncomeBps);
                    const amtStr = privacyMode
                      ? pctStr
                        ? `$••• (${pctStr})`
                        : '$•••'
                      : pctStr
                        ? `${formatMinorMoney(node.value ?? 0, 'USD', { showCents: false })} (${pctStr})`
                        : formatMinorMoney(node.value ?? 0, 'USD', { showCents: false });
                    const isSelected =
                      selectedNodeId === node.id ||
                      inspectedNodeId === node.id ||
                      zoomedNodeId === node.id;
                    const indicator =
                      viewMode === 'groups' && node.isDrillable && !zoomedNodeId
                        ? selectedNodeId === node.id
                          ? ' ▾'
                          : ' ▸'
                        : '';
                    const canInspect = Boolean(node.raw);
                    const provMeta = getProvenanceMeta(node.raw?.provenance);
                    const titleText = privacyMode
                      ? `${node.name}${provMeta ? ` · ${provMeta.label}` : ''}`
                      : `${node.name}${provMeta ? ` · ${provMeta.label}` : ''} (${amtStr})`;
                    return (
                      <g
                        key={node.id || idx}
                        data-testid={`sankey-node-${node.id}`}
                        className={canInspect || node.isDrillable ? 'cursor-pointer' : undefined}
                        style={{
                          opacity: hoveredNodeIdx !== null && hoveredNodeIdx !== idx ? 0.5 : 1,
                        }}
                        onMouseEnter={() => setHoveredNodeIdx(idx)}
                        onMouseLeave={() => setHoveredNodeIdx(null)}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          if (node.id) {
                            zoomIntoNode(node.id);
                          }
                        }}
                        onClick={() => {
                          if (viewMode === 'groups' && node.isDrillable && !zoomedNodeId) {
                            if (selectedNodeId === node.id && inspectedNodeId === node.id) {
                              setSelectedNodeId(null);
                              setInspectedNodeId(null);
                            } else {
                              setSelectedNodeId(node.id);
                              setInspectedNodeId(node.id);
                            }
                          } else if (canInspect) {
                            setInspectedNodeId((prev) => (prev === node.id ? null : node.id));
                          }
                        }}
                      >
                        <title>{titleText}</title>
                        <rect
                          x={x0 - 4}
                          y={y0}
                          width={Math.max(20, x1 - x0 + 8)}
                          height={Math.max(4, y1 - y0)}
                          fill="transparent"
                        />
                        <rect
                          x={x0}
                          y={y0}
                          width={Math.max(4, x1 - x0)}
                          height={Math.max(4, y1 - y0)}
                          rx={4}
                          fill={node.color}
                          stroke={isSelected ? 'var(--text-primary)' : undefined}
                          strokeWidth={isSelected ? 1.5 : undefined}
                        />
                        <text
                          x={labelX}
                          y={midY}
                          textAnchor={isRight ? 'end' : 'start'}
                          pointerEvents="none"
                        >
                          <tspan
                            x={labelX}
                            dy="-0.2em"
                            fontSize={11}
                            fontWeight={isSelected ? 600 : 400}
                            fill={isSelected ? 'var(--text-primary)' : 'var(--text-secondary)'}
                          >
                            {node.name}
                            {indicator}
                          </tspan>
                          <tspan
                            x={labelX}
                            dy="1.15em"
                            fontSize={11}
                            fontWeight={600}
                            className="tabular-nums"
                            fill="var(--text-primary)"
                          >
                            {amtStr}
                          </tspan>
                        </text>
                      </g>
                    );
                  })}
                </g>
              </svg>
            );
          })()}
        </div>
      )}

      {inspectedNode &&
        (isModelProvenanceNode(inspectedNode) &&
        !(inspectedNode.tx_ids?.length || inspectedNode.category_ids?.length) ? (
          <SankeyModelInspector
            node={inspectedNode}
            onClose={() => setInspectedNodeId(null)}
            onNavigate={onNavigate}
          />
        ) : queryClient ? (
          <SankeyTransactionInspector
            node={inspectedNode}
            summary={summary}
            scope={scope}
            includeTransfers={includeTransfers}
            onClose={() => setInspectedNodeId(null)}
            onNavigate={onNavigate}
          />
        ) : null)}
    </div>
  );
}

export const CashflowSankey = memo(CashflowSankeyImpl);
