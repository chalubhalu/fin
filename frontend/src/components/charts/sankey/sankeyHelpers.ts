import { sankey as d3Sankey } from 'd3-sankey';
import type { SankeyNodeDTO } from '../../../types/api';

export type ViewMode = 'groups' | 'all' | 'accounts' | 'table';

export interface SankeyNodeDatum {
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
  y0?: number;
  y1?: number;
  value?: number;
}

export interface SankeyLinkDatum {
  source: number;
  target: number;
  value: number;
  flowType?: string | null;
}

export interface SankeyLabelLayout {
  x: number;
  y: number;
  textAnchor: 'start' | 'end';
  displayName: string;
  compact: boolean;
  hidden: boolean;
}

export const FLOW_TYPE_LABELS: Record<string, { label: string; color: string }> = {
  income: { label: 'Income', color: '#10B981' },
  own_transfer: { label: 'Own Transfer', color: '#3B82F6' },
  investment: { label: 'Investment', color: '#8B5CF6' },
  external_payment: { label: 'External Payment', color: '#EA580C' },
  retained: { label: 'Retained', color: '#64748B' },
};

export const PROVENANCE_META: Record<string, { label: string; color: string; bg: string }> = {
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

export const MODEL_SOURCE_LABELS: Record<string, string> = {
  payroll_pretax: '401(k) Pre-Tax',
  payroll_aftertax: 'Mega Backdoor',
  employer_match: 'Employer Match',
  payroll_rsu: 'RSU / Equity Vest',
  post_tax_surplus: 'Post-Tax Surplus',
};

export function getProvenanceMeta(provenance?: string | null): { label: string; color: string; bg: string } | null {
  if (!provenance) return null;
  return (
    PROVENANCE_META[provenance] ?? {
      label: provenance,
      color: 'var(--text-secondary)',
      bg: 'var(--bg-surface-subtle)',
    }
  );
}

export function isModelProvenanceNode(node: SankeyNodeDTO): boolean {
  return (
    node.provenance === 'model' ||
    node.provenance === 'model_ytd' ||
    (Array.isArray(node.model_items) && node.model_items.length > 0)
  );
}

export function formatPct(bps: number | null | undefined): string | null {
  if (bps === null || bps === undefined || !Number.isFinite(bps)) return null;
  return `${(bps / 100).toFixed(1)}%`;
}

export function truncateLabel(text: string, maxChars: number): string {
  if (text.length <= maxChars) return text;
  if (maxChars <= 2) return text.slice(0, maxChars);
  return `${text.slice(0, maxChars - 1).trimEnd()}…`;
}

export function buildSankeyGraph(
  nodes: SankeyNodeDatum[],
  links: SankeyLinkDatum[],
  containerWidth = 860,
) {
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
  const columnCount = Math.max(1, distinctLevels.length);
  const chartWidth = Math.max(680, Math.min(1200, Math.round(containerWidth || 860)));
  const svgHeight = Math.max(400, Math.min(920, maxPerCol * 52 + 72));
  const nodePadding = Math.max(
    10,
    Math.min(22, Math.floor((svgHeight * 0.42) / Math.max(maxPerCol - 1, 1))),
  );

  const generator = d3Sankey<SankeyNodeDatum, SankeyLinkDatum>()
    .nodeWidth(12)
    .nodePadding(nodePadding)
    .nodeAlign((node, n) => Math.min(Math.max(0, node.level ?? 0), Math.max(0, n - 1)))
    .extent([
      [16, 20],
      [chartWidth - 16, svgHeight - 20],
    ]);

  const graph = generator({
    nodes: normalizedNodes,
    links: links.map((l) => ({ ...l })),
  });
  return { ...graph, svgHeight, chartWidth, columnCount };
}

/**
 * Collision-aware label layout modeled after we-promise/sure's Sankey controller:
 * - Leftmost column labels sit right of bars; rightmost sit left; middle columns pick the wider gap.
 * - Truncates text to fit within the column gap so labels never collide horizontally across columns.
 * - Places high-priority (selected/hovered, then highest-value) labels first and nudges within ±18px;
 *   remaining tight-packed labels are hidden instead of overlapping and revealed on hover.
 */
export function computeSankeyLabelLayouts(
  nodes: SankeyNodeDatum[],
  chartWidth: number,
  svgHeight: number,
  priorityNodeIds: Set<string> = new Set(),
): Map<string, SankeyLabelLayout> {
  const result = new Map<string, SankeyLabelLayout>();
  if (nodes.length === 0) return result;

  const levels = Array.from(new Set(nodes.map((n) => n.level ?? 0))).sort((a, b) => a - b);
  const minLevel = levels[0] ?? 0;
  const maxLevel = levels[levels.length - 1] ?? 0;
  const columnCount = Math.max(1, levels.length);
  const colGap = (chartWidth - 32) / Math.max(1, columnCount - 1);
  const maxLabelPx = Math.max(84, colGap * 0.62);
  const maxChars = Math.max(10, Math.floor(maxLabelPx / 6.6));

  const nodesByLevel = new Map<number, SankeyNodeDatum[]>();
  for (const n of nodes) {
    const lvl = n.level ?? 0;
    const arr = nodesByLevel.get(lvl) ?? [];
    arr.push(n);
    nodesByLevel.set(lvl, arr);
  }

  for (const [lvl, colNodes] of nodesByLevel.entries()) {
    const isDenseCol = colNodes.length >= 8;
    const sorted = [...colNodes].sort((a, b) => {
      const aPri = priorityNodeIds.has(a.id) ? 1 : 0;
      const bPri = priorityNodeIds.has(b.id) ? 1 : 0;
      if (aPri !== bPri) return bPri - aPri;
      return (b.value ?? 0) - (a.value ?? 0);
    });

    const placedIntervals: Array<[number, number]> = [];
    const overlaps = (top: number, bottom: number) =>
      placedIntervals.some(([pTop, pBot]) => top < pBot && bottom > pTop);

    for (const node of sorted) {
      const x0 = node.x0 ?? 0;
      const x1 = node.x1 ?? 0;
      const y0 = node.y0 ?? 0;
      const y1 = node.y1 ?? 0;
      const barH = Math.max(4, y1 - y0);
      const midY = (y0 + y1) / 2;

      const putLeft =
        lvl === maxLevel && lvl !== minLevel
          ? true
          : lvl === minLevel
            ? false
            : x0 >= chartWidth * 0.55;
      const labelX = putLeft ? x0 - 8 : x1 + 8;
      const textAnchor: 'start' | 'end' = putLeft ? 'end' : 'start';

      const compact = isDenseCol && barH < 14;
      const labelH = compact ? 18 : 30;
      const halfH = labelH / 2;

      const clampY = (cand: number) => Math.max(halfH + 6, Math.min(svgHeight - halfH - 6, cand));
      const baseY = clampY(midY);

      const candidateOffsets = [0, -10, 10, -18, 18];
      let chosenY: number | null = null;
      for (const offset of candidateOffsets) {
        const cy = clampY(baseY + offset);
        const top = cy - halfH;
        const bottom = cy + halfH;
        if (!overlaps(top, bottom)) {
          chosenY = cy;
          placedIntervals.push([top, bottom]);
          break;
        }
      }

      const displayName = truncateLabel(node.name, maxChars);
      result.set(node.id, {
        x: labelX,
        y: chosenY ?? baseY,
        textAnchor,
        displayName,
        compact,
        hidden: chosenY === null,
      });
    }
  }

  return result;
}
