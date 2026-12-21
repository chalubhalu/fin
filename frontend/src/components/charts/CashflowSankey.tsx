import { memo, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { sankeyLinkHorizontal } from 'd3-sankey';
import { QueryClientContext } from '@tanstack/react-query';
import { Table } from 'lucide-react';
import {
  type CashflowSummary,
  type ViewScope,
} from '../../types/api';
import type { NavRoute } from '../layout/AppShell';
import { SensitiveValue } from '../ui/SensitiveValue';
import { useUiStore } from '../../stores/ui-store';
import { formatMinorCompact, formatMinorMoney } from '../../lib/money';
import {
  FLOW_TYPE_LABELS,
  buildSankeyGraph,
  computeSankeyLabelLayouts,
  formatPct,
  getProvenanceMeta,
  isModelProvenanceNode,
  type SankeyLinkDatum,
  type SankeyNodeDatum,
  type ViewMode,
} from './sankey/sankeyHelpers';
import {
  ProvenanceBadge,
  SankeyModelInspector,
  SankeyTransactionInspector,
} from './sankey/SankeyInspectors';

interface CashflowSankeyProps {
  summary: CashflowSummary;
  scope?: ViewScope | undefined;
  includeTransfers?: boolean | undefined;
  onNavigate?: ((route: NavRoute) => void) | undefined;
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
  const [containerWidth, setContainerWidth] = useState<number>(860);
  const [isMobile, setIsMobile] = useState<boolean>(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(max-width: 639px)').matches
      : false,
  );
  const [mobileDisplay, setMobileDisplay] = useState<'list' | 'chart' | 'table'>(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia('(max-width: 639px)').matches
        ? 'list'
        : 'chart'
      : 'chart',
  );
  const containerRef = useRef<HTMLDivElement | null>(null);
  const privacyMode = useUiStore((s) => s.privacyMode);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(max-width: 639px)');
    const onChange = (e: MediaQueryListEvent) => {
      setIsMobile(e.matches);
      setMobileDisplay(e.matches ? 'list' : 'chart');
    };
    setIsMobile(mq.matches);
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', onChange);
      return () => mq.removeEventListener('change', onChange);
    }
    return undefined;
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const measure = () => {
      if (el.clientWidth >= 320) {
        setContainerWidth(el.clientWidth);
      }
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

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
          return buildSankeyGraph(nodes, links, containerWidth);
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
          return buildSankeyGraph(nodes, links, containerWidth);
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

    return buildSankeyGraph(nodes, links, containerWidth);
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
    containerWidth,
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
                  ({hoveredLinkPct} of total flow)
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
                  ({hoveredNodePct} of total flow)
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

        <div className="flex items-center gap-2 shrink-0 flex-wrap max-w-full overflow-x-auto">
          <div
            data-testid="sankey-mobile-switcher"
            className="inline-flex items-center rounded-lg border p-0.5 text-xs shrink-0"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            {(
              [
                { id: 'list', label: 'Flow List' },
                { id: 'chart', label: 'Chart' },
                { id: 'table', label: 'Table' },
              ] as const
            ).map((opt) => {
              const active = (viewMode === 'table' ? 'table' : mobileDisplay) === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  data-testid={`sankey-mobile-tab-${opt.id}`}
                  onClick={() => {
                    setMobileDisplay(opt.id);
                    if (opt.id === 'table') {
                      setViewMode('table');
                    } else if (viewMode === 'table') {
                      setViewMode('groups');
                    }
                  }}
                  className="min-h-[36px] sm:min-h-0 px-2.5 py-1 rounded-md font-medium cursor-pointer shrink-0 whitespace-nowrap"
                  style={{
                    backgroundColor: active ? 'var(--bg-surface)' : 'transparent',
                    color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                  }}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
          {viewMode !== 'table' && mobileDisplay === 'chart' && (
            <div
              className="inline-flex items-center rounded-lg border p-0.5 text-xs shrink-0"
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
                className="min-h-[36px] sm:min-h-0 px-1.5 py-0.5 rounded-md font-medium cursor-pointer"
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
                className="min-h-[36px] sm:min-h-0 px-1.5 py-0.5 rounded-md font-medium tabular-nums cursor-pointer"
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
                className="min-h-[36px] sm:min-h-0 px-1.5 py-0.5 rounded-md font-medium cursor-pointer"
                style={{ color: 'var(--text-secondary)' }}
              >
                +
              </button>
            </div>
          )}

          <div
            className="inline-flex items-center rounded-lg border p-0.5 text-xs shrink-0"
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
            className="min-h-[36px] sm:min-h-0 shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md font-medium cursor-pointer"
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
            className="min-h-[36px] sm:min-h-0 shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md font-medium cursor-pointer"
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
              className="min-h-[36px] sm:min-h-0 shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md font-medium cursor-pointer"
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
            onClick={() => {
              setViewMode((m) => {
                const next = m === 'table' ? 'groups' : 'table';
                setMobileDisplay(next === 'table' ? 'table' : 'list');
                return next;
              });
            }}
            className="inline-flex items-center gap-1 min-h-[36px] sm:min-h-0 shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md font-medium cursor-pointer"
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

      {viewMode === 'table' || mobileDisplay === 'table' ? (
        <div
          className="overflow-x-auto rounded-lg border"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
        >
        <table className="w-full text-xs tabular-nums">
          <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
            <tr>
              <th className="text-left px-3 py-2 font-medium whitespace-nowrap">From</th>
              <th className="text-left px-3 py-2 font-medium whitespace-nowrap">To</th>
              <th className="text-left px-3 py-2 font-medium whitespace-nowrap">Source</th>
              <th className="text-right px-3 py-2 font-medium whitespace-nowrap">Amount</th>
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
                  <td className="px-3 py-1.5 whitespace-nowrap">{sourceName}</td>
                  <td className="px-3 py-1.5 whitespace-nowrap">{targetName}</td>
                  <td className="px-3 py-1.5 whitespace-nowrap">
                    {linkProvenance ? (
                      <ProvenanceBadge provenance={linkProvenance} />
                    ) : (
                      <span style={{ color: 'var(--text-muted)' }}>—</span>
                    )}
                  </td>
                  <td className="px-3 py-1.5 text-right whitespace-nowrap">
                    {privacyMode ? '$•••,•••' : formatMinorMoney(l.value)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
      ) : mobileDisplay === 'list' ? (
        <div data-testid="sankey-mobile-flow" className="space-y-3">
          {(() => {
            const maxNodeValue = Math.max(
              1,
              ...layout.nodes.map((n) => n.value ?? 0),
            );
            const levelGroups = new Map<number, SankeyNodeDatum[]>();
            for (const n of layout.nodes) {
              const lvl = n.level ?? 0;
              const list = levelGroups.get(lvl) ?? [];
              list.push(n);
              levelGroups.set(lvl, list);
            }
            const sortedLevels = Array.from(levelGroups.keys()).sort((a, b) => a - b);
            return sortedLevels.map((lvl) => {
              const nodesInLevel = [...(levelGroups.get(lvl) ?? [])].sort(
                (a, b) => (b.value ?? 0) - (a.value ?? 0),
              );
              const stageLabel =
                lvl === 0
                  ? 'Sources'
                  : lvl === 1
                    ? 'Total Flow'
                    : lvl === 2
                      ? 'Allocations & Groups'
                      : 'Breakdown';
              return (
                <div key={lvl} className="space-y-1.5">
                  <div
                    className="text-[11px] font-semibold uppercase tracking-wider px-0.5"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    {stageLabel}
                  </div>
                  <div className="space-y-1.5">
                    {nodesInLevel.map((node) => {
                      const isSelected =
                        selectedNodeId === node.id ||
                        inspectedNodeId === node.id ||
                        zoomedNodeId === node.id;
                      const pctStr = formatPct(node.pctOfIncomeBps);
                      const barPct = Math.max(
                        4,
                        Math.min(100, Math.round(((node.value ?? 0) / maxNodeValue) * 100)),
                      );
                      const canInspect = Boolean(node.raw);
                      return (
                        <button
                          key={node.id}
                          type="button"
                          data-testid={`sankey-mobile-node-${node.id}`}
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
                          className="w-full text-left rounded-xl border p-2.5 min-h-[48px] transition-colors cursor-pointer"
                          style={{
                            borderColor: isSelected ? 'var(--brand-primary)' : 'var(--border-subtle)',
                            backgroundColor: isSelected ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                          }}
                        >
                          <div className="flex items-center gap-2.5">
                            <span
                              className="h-7 w-1.5 rounded-full shrink-0"
                              style={{ backgroundColor: node.color }}
                            />
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-xs font-semibold truncate">{node.name}</span>
                                <span className="text-xs font-semibold tabular-nums shrink-0">
                                  {privacyMode
                                    ? '$•••'
                                    : formatMinorMoney(node.value ?? 0, 'USD', { showCents: false })}
                                </span>
                              </div>
                              <div className="mt-1 flex items-center justify-between gap-2">
                                <div
                                  className="h-1.5 flex-1 rounded-full overflow-hidden"
                                  style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
                                >
                                  <div
                                    className="h-full rounded-full"
                                    style={{
                                      width: `${barPct}%`,
                                      backgroundColor: node.color,
                                    }}
                                  />
                                </div>
                                {pctStr && (
                                  <span
                                    className="text-[10px] tabular-nums shrink-0"
                                    style={{ color: 'var(--text-secondary)' }}
                                  >
                                    {pctStr} of total flow
                                  </span>
                                )}
                              </div>
                            </div>
                            {(node.isDrillable || canInspect) && (
                              <span
                                className="text-xs shrink-0"
                                style={{ color: 'var(--text-muted)' }}
                              >
                                {isSelected ? '▾' : '▸'}
                              </span>
                            )}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            });
          })()}
        </div>
      ) : (
        <div
          ref={containerRef}
          role="img"
          aria-label={
            privacyMode
              ? 'Cashflow Sankey diagram (amounts hidden)'
              : `Cashflow Sankey diagram for ${summary.month}`
          }
          className="w-full overflow-x-auto select-none"
        >
          {isMobile && mobileDisplay === 'chart' && (
            <div
              data-testid="sankey-mobile-chart-hint"
              className="mb-1.5 text-[11px] text-center"
              style={{ color: 'var(--text-muted)' }}
            >
              Swipe sideways to explore chart
            </div>
          )}
          {(() => {
            const baseW = layout.chartWidth ?? 860;
            const baseH = layout.svgHeight;
            const vbW = baseW / zoomScale;
            const vbH = baseH / zoomScale;
            const maxPanX = Math.max(0, (baseW - vbW) / 2);
            const maxPanY = Math.max(0, (baseH - vbH) / 2);
            const vbX = Math.max(0, Math.min(baseW - vbW, maxPanX + panOffset.x));
            const vbY = Math.max(0, Math.min(baseH - vbH, maxPanY + panOffset.y));
            const sanitizeGradId = (s: string, t: string, idx: number) =>
              `sankey-grad-${s.replace(/[^a-zA-Z0-9_-]/g, '_')}-${t.replace(/[^a-zA-Z0-9_-]/g, '_')}-${idx}`;

            const priorityIds = new Set<string>();
            if (selectedNodeId) priorityIds.add(selectedNodeId);
            if (inspectedNodeId) priorityIds.add(inspectedNodeId);
            if (zoomedNodeId) priorityIds.add(zoomedNodeId);
            if (hoveredNode?.id) priorityIds.add(hoveredNode.id);
            const labelLayouts = computeSankeyLabelLayouts(
              layout.nodes as SankeyNodeDatum[],
              baseW,
              baseH,
              priorityIds,
            );
            const hiddenCount = Array.from(labelLayouts.values()).filter((l) => l.hidden).length;

            return (
              <>
              {hiddenCount > 0 && (
                <div
                  data-testid="sankey-hidden-labels-hint"
                  className="mb-1 flex items-center justify-end"
                >
                  <button
                    type="button"
                    onClick={() => {
                      if (isMobile) {
                        setMobileDisplay('list');
                      } else {
                        setViewMode('table');
                      }
                    }}
                    className="rounded-full border px-2 py-0.5 text-[10px] font-medium cursor-pointer"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--text-muted)',
                    }}
                  >
                    {hiddenCount} small {hiddenCount === 1 ? 'item' : 'items'} — hover or click to inspect
                  </button>
                </div>
              )}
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
                        x2={tNode.x0 ?? baseW - 16}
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
                    const isHoveredNode = hoveredNodeIdx === idx;
                    const isSelected =
                      selectedNodeId === node.id ||
                      inspectedNodeId === node.id ||
                      zoomedNodeId === node.id;
                    const labelLayout = labelLayouts.get(node.id);
                    const barMidY = labelLayout?.barMidY ?? (y0 + y1) / 2;
                    const labelX = labelLayout?.x ?? x1 + 8;
                    const labelY = labelLayout?.y ?? barMidY;
                    const textAnchor = labelLayout?.textAnchor ?? 'start';
                    const showText = !labelLayout?.hidden || isHoveredNode || isSelected;
                    const pctStr = formatPct(node.pctOfIncomeBps);
                    const isNarrowLane =
                      Boolean(labelLayout && labelLayout.maxWidth < 116) &&
                      !isHoveredNode &&
                      !isSelected;
                    const formattedAmt = privacyMode
                      ? '$•••'
                      : isNarrowLane
                        ? formatMinorCompact(node.value ?? 0)
                        : formatMinorMoney(node.value ?? 0, 'USD', { showCents: false });
                    const amtStr = pctStr ? `${formattedAmt} (${pctStr})` : formattedAmt;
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
                    const shownName = isHoveredNode
                      ? node.name
                      : (labelLayout?.displayName ?? node.name);
                    const compactMode = Boolean(labelLayout?.compact && !isHoveredNode && !isSelected);
                    const haloText = compactMode
                      ? `${shownName}${indicator} · ${amtStr}`
                      : `${shownName}${indicator}`;
                    const rawHaloW = Math.max(haloText.length, amtStr.length) * 6.5 + 14;
                    const maxLaneHaloW = labelLayout?.maxWidth ?? 160;
                    const haloW = isHoveredNode
                      ? Math.min(260, rawHaloW)
                      : Math.min(maxLaneHaloW, rawHaloW);
                    const haloH = compactMode ? 20 : 34;
                    const haloX = textAnchor === 'end' ? labelX - haloW + 5 : labelX - 5;
                    const showLeaderLine = showText && Math.abs(labelY - barMidY) > 10;

                    return (
                      <g
                        key={node.id || idx}
                        data-testid={`sankey-node-${node.id}`}
                        className={canInspect || node.isDrillable ? 'cursor-pointer' : undefined}
                        style={{
                          opacity: hoveredNodeIdx !== null && !isHoveredNode ? 0.45 : 1,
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
                        {showLeaderLine && (
                          <path
                            d={`M ${x1 + 1} ${barMidY} L ${x1 + 4} ${barMidY} L ${x1 + 4} ${labelY} L ${labelX - 2} ${labelY}`}
                            stroke={node.color}
                            strokeWidth={1}
                            strokeOpacity={0.45}
                            fill="none"
                            pointerEvents="none"
                          />
                        )}
                        {showText && !isHoveredNode && !isSelected && (
                          <rect
                            x={haloX}
                            y={labelY - haloH / 2}
                            width={haloW}
                            height={haloH}
                            rx={5}
                            fill="transparent"
                          />
                        )}
                        {showText &&
                          !isHoveredNode &&
                          !isSelected &&
                          (compactMode ? (
                            <text
                              x={labelX}
                              y={labelY}
                              dy="0.35em"
                              fontSize={isNarrowLane ? 10 : 10.5}
                              fontWeight={500}
                              textAnchor={textAnchor}
                              fill="var(--text-primary)"
                            >
                              {shownName}
                              {indicator} ·{' '}
                              <tspan className="tabular-nums" fontWeight={600}>
                                {amtStr}
                              </tspan>
                            </text>
                          ) : (
                            <text
                              x={labelX}
                              y={labelY}
                              textAnchor={textAnchor}
                            >
                              <tspan
                                x={labelX}
                                dy="-0.2em"
                                fontSize={isNarrowLane ? 10 : 11}
                                fontWeight={500}
                                fill="var(--text-secondary)"
                              >
                                {shownName}
                                {indicator}
                              </tspan>
                              <tspan
                                x={labelX}
                                dy="1.15em"
                                fontSize={isNarrowLane ? 10 : 11}
                                fontWeight={600}
                                className="tabular-nums"
                                fill="var(--text-primary)"
                              >
                                {amtStr}
                              </tspan>
                            </text>
                          ))}
                      </g>
                    );
                  })}
                </g>
                {/* Top-layer active/hovered node label pill so it never sits behind adjacent bars */}
                <g data-testid="sankey-active-label-layer" pointerEvents="none">
                  {layout.nodes.map((node, idx) => {
                    const isHoveredNode = hoveredNodeIdx === idx;
                    const isSelected =
                      selectedNodeId === node.id ||
                      inspectedNodeId === node.id ||
                      zoomedNodeId === node.id;
                    if (!isHoveredNode && !isSelected) return null;
                    const x1 = node.x1 ?? 0;
                    const y0 = node.y0 ?? 0;
                    const y1 = node.y1 ?? 0;
                    const labelLayout = labelLayouts.get(node.id);
                    const barMidY = labelLayout?.barMidY ?? (y0 + y1) / 2;
                    const labelX = labelLayout?.x ?? x1 + 8;
                    const labelY = labelLayout?.y ?? barMidY;
                    const textAnchor = labelLayout?.textAnchor ?? 'start';
                    const pctStr = formatPct(node.pctOfIncomeBps);
                    const baseAmt = privacyMode
                      ? '$•••'
                      : formatMinorMoney(node.value ?? 0, 'USD', { showCents: false });
                    const amtStr = pctStr ? `${baseAmt} (${pctStr})` : baseAmt;
                    const indicator =
                      viewMode === 'groups' && node.isDrillable && !zoomedNodeId
                        ? selectedNodeId === node.id
                          ? ' ▾'
                          : ' ▸'
                        : '';
                    const shownName = isHoveredNode
                      ? node.name
                      : (labelLayout?.displayName ?? node.name);
                    const haloText = `${shownName}${indicator}`;
                    const rawHaloW = Math.max(haloText.length, amtStr.length) * 6.5 + 14;
                    const maxLaneHaloW = labelLayout?.maxWidth ?? 160;
                    const haloW = isHoveredNode
                      ? Math.min(260, rawHaloW)
                      : Math.min(maxLaneHaloW, rawHaloW);
                    const haloH = 34;
                    const haloX = textAnchor === 'end' ? labelX - haloW + 5 : labelX - 5;

                    return (
                      <g key={`active-${node.id || idx}`}>
                        <rect
                          x={haloX}
                          y={labelY - haloH / 2}
                          width={haloW}
                          height={haloH}
                          rx={5}
                          fill="var(--bg-surface)"
                          fillOpacity={0.96}
                          stroke="var(--border-subtle)"
                          strokeWidth={0.75}
                        />
                        <text x={labelX} y={labelY} textAnchor={textAnchor}>
                          <tspan
                            x={labelX}
                            dy="-0.2em"
                            fontSize={11}
                            fontWeight={600}
                            fill="var(--text-primary)"
                          >
                            {shownName}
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
              </>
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
