import { memo, useMemo, useState } from 'react';
import type {
  LedgerNetworkEdge,
  LedgerNetworkNode,
  LedgerNetworkResponse,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../ui/SensitiveValue';
import { formatMinorMoney } from '../../lib/money';

interface LedgerNetworkViewProps {
  data: LedgerNetworkResponse;
}

type TableFilter = 'all' | 'internal' | 'external' | 'gaps';

const EDGE_STYLE: Record<
  LedgerNetworkEdge['edge_kind'],
  { color: string; dashed: boolean; label: string }
> = {
  internal_paired: { color: '#6366F1', dashed: false, label: 'Paired Internal Transfer' },
  internal_one_sided: { color: '#F59E0B', dashed: true, label: 'One-Sided Internal Transfer' },
  external_inflow: { color: '#10B981', dashed: false, label: 'External Inflow' },
  external_outflow: { color: '#F97316', dashed: false, label: 'External Outflow' },
};

function coverageLabel(cov: LedgerNetworkNode['ledger_coverage']): string {
  if (cov === 'full') return 'Full ledger';
  if (cov === 'partial') return 'Partial';
  if (cov === 'balance_only') return 'Balance-only';
  return '—';
}

function moneyOrDash(
  val: number | null | undefined,
  privacyMode: boolean,
  signed = false,
): string {
  if (val === null || val === undefined) return '—';
  if (privacyMode) return '$•••';
  return formatMinorMoney(val, 'USD', { showCents: false, signed });
}

interface PositionedNode {
  node: LedgerNetworkNode;
  x: number;
  y: number;
  w: number;
  h: number;
}

function LedgerNetworkViewImpl({ data }: LedgerNetworkViewProps) {
  const privacyMode = useUiStore((s) => s.privacyMode);
  const [tableFilter, setTableFilter] = useState<TableFilter>('all');
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const [showMobileGraph, setShowMobileGraph] = useState<boolean>(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? !window.matchMedia('(max-width: 639px)').matches
      : true,
  );

  const rec = data.reconciliation;

  const { positioned, nodePosMap, svgHeight } = useMemo(() => {
    const extSources = data.nodes.filter((n) => n.role === 'external_source');
    const depAccounts = data.nodes.filter(
      (n) => n.party === 'internal' && n.role === 'depository',
    );
    const creditAccounts = data.nodes.filter(
      (n) => n.party === 'internal' && (n.role === 'credit' || n.role === 'loan'),
    );
    const invAccounts = data.nodes.filter(
      (n) => n.party === 'internal' && n.role === 'investment',
    );
    const extDests = data.nodes.filter((n) => n.role === 'external_destination');

    const columns: Array<{ items: LedgerNetworkNode[]; x: number; w: number }> = [
      { items: extSources, x: 18, w: 176 },
      { items: depAccounts, x: 230, w: 172 },
      { items: creditAccounts, x: 424, w: 172 },
      { items: invAccounts, x: 618, w: 172 },
      { items: extDests, x: 814, w: 168 },
    ];

    const maxLen = Math.max(1, ...columns.map((c) => c.items.length));
    const cardH = 58;
    const gapY = 14;
    const topPad = 40;
    const height = Math.max(300, topPad + maxLen * (cardH + gapY) + 24);

    const placed: PositionedNode[] = [];
    const map = new Map<string, PositionedNode>();

    for (const col of columns) {
      col.items.forEach((node, idx) => {
        const pn: PositionedNode = {
          node,
          x: col.x,
          y: topPad + idx * (cardH + gapY),
          w: col.w,
          h: cardH,
        };
        placed.push(pn);
        map.set(node.id, pn);
      });
    }

    return { positioned: placed, nodePosMap: map, svgHeight: height };
  }, [data.nodes]);

  const activeNodeId = hoveredNodeId ?? selectedNodeId;
  const activeEdgeId = hoveredEdgeId ?? selectedEdgeId;

  const selectedEdge = activeEdgeId
    ? data.edges.find((e) => e.id === activeEdgeId) ?? null
    : null;
  const selectedNode = activeNodeId
    ? data.nodes.find((n) => n.id === activeNodeId) ?? null
    : null;

  const filteredTableNodes = useMemo(() => {
    return data.nodes.filter((n) => {
      if (tableFilter === 'internal') return n.party === 'internal';
      if (tableFilter === 'external') return n.party === 'external';
      if (tableFilter === 'gaps') {
        return (
          (n.variance_minor !== null && n.variance_minor !== undefined && n.variance_minor !== 0) ||
          n.ledger_coverage === 'balance_only' ||
          n.ledger_coverage === 'partial'
        );
      }
      return true;
    });
  }, [data.nodes, tableFilter]);

  const internalTotals = useMemo(() => {
    const internals = data.nodes.filter((n) => n.party === 'internal');
    return internals.reduce(
      (acc, n) => ({
        extIn: acc.extIn + n.external_in_minor,
        intIn: acc.intIn + n.internal_in_minor,
        intOut: acc.intOut + n.internal_out_minor,
        extOut: acc.extOut + n.external_out_minor,
        netFlow: acc.netFlow + n.ledger_net_flow_minor,
      }),
      { extIn: 0, intIn: 0, intOut: 0, extOut: 0, netFlow: 0 },
    );
  }, [data.nodes]);

  return (
    <div className="space-y-5" data-testid="ledger-network-view">
      {/* 1. Reconciliation Proof Bar (4 KPI cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div
          className="rounded-[14px] border p-4 space-y-1"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
            External Cashflow
          </div>
          <div className="text-lg font-semibold tabular-nums">
            <SensitiveValue kind="money" amountMinor={rec.net_external_cashflow_minor} signed showCents={false} />
          </div>
          <div className="text-[11px] flex items-center justify-between gap-2 tabular-nums" style={{ color: 'var(--text-secondary)' }}>
            <span>In: <SensitiveValue kind="money" amountMinor={rec.external_inflows_minor} showCents={false} /></span>
            <span>Out: <SensitiveValue kind="money" amountMinor={rec.external_outflows_minor} showCents={false} /></span>
          </div>
        </div>

        <div
          className="rounded-[14px] border p-4 space-y-1"
          data-testid="kpi-internal-transfers"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
            Internal Transfers
          </div>
          <div className="flex items-center gap-2">
            <span className="text-lg font-semibold tabular-nums">
              <SensitiveValue kind="money" amountMinor={rec.internal_paired_volume_minor} showCents={false} />
            </span>
            <span
              className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
              style={{
                backgroundColor:
                  rec.unmatched_transfer_gap_minor === 0
                    ? 'var(--status-fresh-bg)'
                    : 'var(--status-stale-bg)',
                color:
                  rec.unmatched_transfer_gap_minor === 0
                    ? 'var(--status-fresh)'
                    : 'var(--status-stale)',
              }}
            >
              {rec.unmatched_transfer_gap_minor === 0
                ? '$0.00 Reconciled'
                : `Gap: ${moneyOrDash(rec.unmatched_transfer_gap_minor, privacyMode, true)}`}
            </span>
          </div>
          <div className="text-[11px] tabular-nums" style={{ color: 'var(--text-secondary)' }}>
            1-sided out: <SensitiveValue kind="money" amountMinor={rec.internal_one_sided_out_minor} showCents={false} /> · in:{' '}
            <SensitiveValue kind="money" amountMinor={rec.internal_one_sided_in_minor} showCents={false} />
          </div>
        </div>

        <div
          className="rounded-[14px] border p-4 space-y-1"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
            Ledger Coverage
          </div>
          <div className="text-lg font-semibold tabular-nums">
            {rec.accounts_with_ledger} / {rec.accounts_total} accounts with ledgers
          </div>
          <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            {rec.accounts_balance_only} balance-only · {rec.equity_trades_excluded_count} equity trades excluded
          </div>
        </div>

        <div
          className="rounded-[14px] border p-4 space-y-1"
          data-testid="kpi-ledger-variance"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
            Depository &amp; Credit Variance
          </div>
          <div className="flex items-center gap-2">
            <span
              className="text-lg font-semibold tabular-nums"
              style={{
                color:
                  rec.total_depository_credit_variance_minor === 0
                    ? 'var(--fin-gain)'
                    : 'var(--status-stale)',
              }}
            >
              {rec.total_depository_credit_variance_minor === 0 ? (
                '$0.00 Balanced'
              ) : (
                <SensitiveValue
                  kind="money"
                  amountMinor={rec.total_depository_credit_variance_minor}
                  showCents={false}
                />
              )}
            </span>
          </div>
          <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            Window: {data.start_date} → {data.end_date}
          </div>
        </div>
      </div>

      {/* 2. Interactive Internal vs External Account Network SVG */}
      <section
        className="rounded-[14px] border p-4 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="text-sm font-semibold">Internal vs. External Account Network</div>
            <button
              type="button"
              data-testid="ledger-network-mobile-toggle"
              onClick={() => setShowMobileGraph((v) => !v)}
              className="rounded-lg border px-2.5 py-1 min-h-[34px] sm:min-h-0 text-[11px] font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              {showMobileGraph ? 'Cards' : 'Network'}
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#10B981' }} />
              <span>External Inflow</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#6366F1' }} />
              <span>Paired Transfer</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-dashed" style={{ borderColor: '#F59E0B' }} />
              <span>One-Sided Gap</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-4 rounded-sm" style={{ backgroundColor: '#F97316' }} />
              <span>External Outflow</span>
            </span>
          </div>
        </div>

        {/* Inspector strip */}
        <div
          data-testid="ledger-network-inspector"
          className="min-h-[32px] flex items-center rounded-lg px-3 py-1.5 text-xs"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          {selectedEdge ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                {selectedEdge.source_label} → {selectedEdge.target_label}
              </span>
              <span className="tabular-nums font-semibold" style={{ color: 'var(--text-primary)' }}>
                {moneyOrDash(selectedEdge.amount_minor, privacyMode)}
              </span>
              <span>({selectedEdge.tx_count} txns)</span>
              <span
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                style={{
                  backgroundColor: selectedEdge.reconciled
                    ? 'var(--status-fresh-bg)'
                    : 'var(--status-stale-bg)',
                  color: selectedEdge.reconciled
                    ? 'var(--status-fresh)'
                    : 'var(--status-stale)',
                }}
              >
                {selectedEdge.reconciled ? 'Reconciled' : 'Unreconciled'}
              </span>
              {selectedEdge.note && (
                <span style={{ color: 'var(--status-stale)' }}>· {selectedEdge.note}</span>
              )}
            </div>
          ) : selectedNode ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                {selectedNode.label}
              </span>
              <span className="uppercase text-[10px] font-semibold px-1.5 py-0.5 rounded" style={{ backgroundColor: 'var(--bg-surface)' }}>
                {selectedNode.party}
              </span>
              <span>{selectedNode.tx_count} txns</span>
              <span>
                Net Flow: <strong className="tabular-nums">{moneyOrDash(selectedNode.ledger_net_flow_minor, privacyMode, true)}</strong>
              </span>
              {selectedNode.variance_reason && (
                <span style={{ color: 'var(--status-stale)' }}>· {selectedNode.variance_reason}</span>
              )}
            </div>
          ) : (
            <span>Click or hover any account or transfer edge to inspect reconciliation details.</span>
          )}
        </div>

        {/* Card List (default on < 640px, toggleable on desktop too) */}
        {!showMobileGraph && (
          <div className="space-y-3" data-testid="ledger-network-mobile-list">
            {(
              [
                {
                  title: 'Internal Accounts',
                  nodes: data.nodes.filter((n) => n.party === 'internal'),
                },
                {
                  title: 'External Counterparties',
                  nodes: data.nodes.filter((n) => n.party !== 'internal'),
                },
              ] as const
            ).map((group) =>
              group.nodes.length === 0 ? null : (
                <div key={group.title} className="space-y-1.5">
                  <div
                    className="text-[11px] font-semibold uppercase tracking-wider"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    {group.title}
                  </div>
                  <div className="space-y-1.5">
                    {group.nodes.map((n) => {
                      const isSelected = selectedNodeId === n.id;
                      const totalIn = n.external_in_minor + n.internal_in_minor;
                      const totalOut = n.external_out_minor + n.internal_out_minor;
                      const netMinor = n.ledger_net_flow_minor;
                      return (
                        <button
                          key={n.id}
                          type="button"
                          onClick={() => {
                            setSelectedNodeId(n.id);
                            setSelectedEdgeId(null);
                          }}
                          className="w-full text-left rounded-lg border p-2.5 min-h-[48px] transition-colors cursor-pointer"
                          style={{
                            borderColor: isSelected ? 'var(--brand-primary)' : 'var(--border-subtle)',
                            backgroundColor: isSelected ? 'var(--brand-subtle)' : 'var(--bg-surface)',
                          }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="text-xs font-semibold truncate">{n.label}</div>
                              <div className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                                {n.role.replace(/_/g, ' ')} · {n.tx_count} tx
                              </div>
                            </div>
                            <div className="text-right tabular-nums shrink-0">
                              <div
                                className="text-xs font-semibold"
                                style={{
                                  color: netMinor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                                }}
                              >
                                {netMinor >= 0 ? '+' : ''}
                                <SensitiveValue kind="money" amountMinor={netMinor} showCents={false} />
                              </div>
                              <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                                In{' '}
                                <SensitiveValue kind="money" amountMinor={totalIn} showCents={false} /> · Out{' '}
                                <SensitiveValue kind="money" amountMinor={totalOut} showCents={false} />
                              </div>
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ),
            )}
          </div>
        )}

        <div className={`${showMobileGraph ? 'block' : 'hidden'} w-full overflow-x-auto`}>
          <svg
            viewBox={`0 0 996 ${svgHeight}`}
            style={{ height: `${svgHeight}px` }}
            className="w-full min-w-[760px]"
            role="img"
            aria-label="Internal vs external account ledger network"
          >
            {/* Column Headers */}
            <text x="106" y="20" textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-muted)">
              EXTERNAL SOURCES
            </text>
            <text x="316" y="20" textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-muted)">
              BANKING
            </text>
            <text x="510" y="20" textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-muted)">
              CREDIT / LOANS
            </text>
            <text x="704" y="20" textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-muted)">
              INVESTMENTS
            </text>
            <text x="898" y="20" textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--text-muted)">
              EXTERNAL DESTINATIONS
            </text>

            {/* Edges */}
            <g fill="none">
              {data.edges.map((edge) => {
                const src = nodePosMap.get(edge.source_id);
                const tgt = nodePosMap.get(edge.target_id);
                if (!src || !tgt) return null;
                const x1 = src.x + src.w;
                const y1 = src.y + src.h / 2;
                const x2 = tgt.x;
                const y2 = tgt.y + tgt.h / 2;
                const dx = Math.max(40, Math.abs(x2 - x1) * 0.45);
                const d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
                const st = EDGE_STYLE[edge.edge_kind];
                const isHighlighted =
                  activeEdgeId === edge.id ||
                  (activeNodeId !== null &&
                    (edge.source_id === activeNodeId || edge.target_id === activeNodeId));
                const isDimmed = (activeEdgeId !== null || activeNodeId !== null) && !isHighlighted;
                const strokeW = Math.max(1.75, Math.min(7, Math.log10(Math.max(100, edge.amount_minor) / 100) * 1.4));
                return (
                  <path
                    key={edge.id}
                    data-testid={`ledger-edge-${edge.id}`}
                    d={d}
                    stroke={st.color}
                    strokeWidth={strokeW}
                    strokeDasharray={st.dashed ? '6 4' : undefined}
                    strokeOpacity={isDimmed ? 0.18 : 0.85}
                    className="cursor-pointer transition-opacity"
                    onMouseEnter={() => setHoveredEdgeId(edge.id)}
                    onMouseLeave={() => setHoveredEdgeId(null)}
                    onClick={() => setSelectedEdgeId((prev) => (prev === edge.id ? null : edge.id))}
                  />
                );
              })}
            </g>

            {/* Nodes */}
            <g>
              {positioned.map(({ node, x, y, w, h }) => {
                const isExternal = node.party === 'external';
                const borderColor = isExternal
                  ? node.role === 'external_source'
                    ? '#10B981'
                    : '#F97316'
                  : 'var(--border-strong)';
                const isSelected = activeNodeId === node.id;
                const flowAmt =
                  node.role === 'external_source'
                    ? node.external_out_minor
                    : node.role === 'external_destination'
                      ? node.external_in_minor
                      : node.ledger_net_flow_minor;
                return (
                  <g
                    key={node.id}
                    data-testid={`ledger-node-${node.id}`}
                    className="cursor-pointer"
                    onMouseEnter={() => setHoveredNodeId(node.id)}
                    onMouseLeave={() => setHoveredNodeId(null)}
                    onClick={() => setSelectedNodeId((prev) => (prev === node.id ? null : node.id))}
                  >
                    <rect
                      x={x}
                      y={y}
                      width={w}
                      height={h}
                      rx={10}
                      fill="var(--bg-surface)"
                      stroke={isSelected ? 'var(--brand-primary)' : borderColor}
                      strokeWidth={isSelected ? 2 : 1.25}
                      strokeDasharray={isExternal ? '4 3' : undefined}
                    />
                    <text x={x + 10} y={y + 20} fontSize="11.5" fontWeight="600" fill="var(--text-primary)">
                      {node.label.length > 20 ? `${node.label.slice(0, 19)}…` : node.label}
                    </text>
                    <text x={x + 10} y={y + 36} fontSize="10" fontWeight="600" fill={isExternal ? borderColor : 'var(--brand-primary)'}>
                      {isExternal ? 'EXTERNAL' : 'INTERNAL'}
                      {!isExternal && node.ledger_coverage ? ` · ${coverageLabel(node.ledger_coverage)}` : ''}
                    </text>
                    <text x={x + 10} y={y + 50} fontSize="10.5" fill="var(--text-secondary)" className="tabular-nums">
                      {moneyOrDash(flowAmt, privacyMode, !isExternal)}
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>
        </div>
      </section>

      {/* 3. Exact Double-Entry Ledger Reconciliation Table ("Account Ledger Proof") */}
      <section
        className="rounded-[14px] border p-4 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">Account Ledger Proof</h3>
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'internal', label: 'Internal' },
                { id: 'external', label: 'External' },
                { id: 'gaps', label: 'Gaps / Balance-Only' },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setTableFilter(f.id)}
                className="rounded-full px-2.5 py-1 min-h-[36px] sm:min-h-0 text-xs font-medium border cursor-pointer"
                style={{
                  borderColor:
                    tableFilter === f.id ? 'var(--brand-primary)' : 'var(--border-subtle)',
                  backgroundColor:
                    tableFilter === f.id ? 'var(--brand-subtle)' : 'transparent',
                  color:
                    tableFilter === f.id ? 'var(--brand-primary)' : 'var(--text-secondary)',
                }}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-subtle)' }}>
          <table className="w-full text-xs tabular-nums" data-testid="ledger-proof-table">
            <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}>
              <tr>
                <th className="text-left px-2.5 py-2 font-medium whitespace-nowrap">Account</th>
                <th className="text-left px-2.5 py-2 font-medium whitespace-nowrap">Party</th>
                <th className="text-left px-2.5 py-2 font-medium whitespace-nowrap">Coverage</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Opening</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Ext In</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Int In</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Int Out</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Ext Out</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Ledger Net</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Closing</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Balance Δ</th>
                <th className="text-right px-2.5 py-2 font-medium whitespace-nowrap">Variance</th>
              </tr>
            </thead>
            <tbody>
              {filteredTableNodes.map((n) => (
                <tr key={n.id} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <td className="px-2.5 py-2 font-medium whitespace-nowrap">
                    <div>{n.label}</div>
                    {n.variance_reason && (
                      <div className="text-[10px]" style={{ color: 'var(--status-stale)' }}>
                        {n.variance_reason}
                      </div>
                    )}
                  </td>
                  <td className="px-2.5 py-2">
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                      style={{
                        backgroundColor:
                          n.party === 'internal'
                            ? 'var(--brand-subtle)'
                            : 'var(--bg-surface-subtle)',
                        color:
                          n.party === 'internal'
                            ? 'var(--brand-primary)'
                            : 'var(--text-secondary)',
                      }}
                    >
                      {n.party === 'internal' ? 'Internal' : 'External'}
                    </span>
                  </td>
                  <td className="px-2.5 py-2" style={{ color: 'var(--text-secondary)' }}>
                    {coverageLabel(n.ledger_coverage)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.opening_balance_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.external_in_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.internal_in_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.internal_out_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.external_out_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right font-semibold">
                    {moneyOrDash(n.ledger_net_flow_minor, privacyMode, true)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.closing_balance_minor, privacyMode)}
                  </td>
                  <td className="px-2.5 py-2 text-right">
                    {moneyOrDash(n.balance_delta_minor, privacyMode, true)}
                  </td>
                  <td
                    className="px-2.5 py-2 text-right font-semibold"
                    style={{
                      color:
                        n.variance_minor === null || n.variance_minor === undefined
                          ? 'var(--text-muted)'
                          : n.variance_minor === 0
                            ? 'var(--fin-gain)'
                            : 'var(--status-stale)',
                    }}
                  >
                    {moneyOrDash(n.variance_minor, privacyMode, true)}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
              <tr className="border-t font-semibold" style={{ borderColor: 'var(--border-subtle)' }}>
                <td className="px-2.5 py-2" colSpan={4}>
                  Internal Accounts Total
                </td>
                <td className="px-2.5 py-2 text-right">{moneyOrDash(internalTotals.extIn, privacyMode)}</td>
                <td className="px-2.5 py-2 text-right">{moneyOrDash(internalTotals.intIn, privacyMode)}</td>
                <td className="px-2.5 py-2 text-right">{moneyOrDash(internalTotals.intOut, privacyMode)}</td>
                <td className="px-2.5 py-2 text-right">{moneyOrDash(internalTotals.extOut, privacyMode)}</td>
                <td className="px-2.5 py-2 text-right">{moneyOrDash(internalTotals.netFlow, privacyMode, true)}</td>
                <td className="px-2.5 py-2" colSpan={3} />
              </tr>
            </tfoot>
          </table>
        </div>
      </section>
    </div>
  );
}

export const LedgerNetworkView = memo(LedgerNetworkViewImpl);
