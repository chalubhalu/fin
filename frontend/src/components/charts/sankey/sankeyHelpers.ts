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
  barMidY: number;
  textAnchor: 'start' | 'end';
  displayName: string;
  compact: boolean;
  hidden: boolean;
  maxWidth: number;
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
  const svgHeight = Math.max(400, Math.min(920, maxPerCol * 56 + 72));
  const nodePadding = Math.max(
    12,
    Math.min(24, Math.floor((svgHeight * 0.42) / Math.max(maxPerCol - 1, 1))),
  );
  const rightMargin =
    columnCount >= 2 ? Math.min(200, Math.max(150, Math.round(chartWidth * 0.2))) : 16;

  const generator = d3Sankey<SankeyNodeDatum, SankeyLinkDatum>()
    .nodeWidth(12)
    .nodePadding(nodePadding)
    .nodeAlign((node, n) => Math.min(Math.max(0, node.level ?? 0), Math.max(0, n - 1)))
    .extent([
      [16, 24],
      [chartWidth - rightMargin, svgHeight - 24],
    ]);

  const graph = generator({
    nodes: normalizedNodes,
    links: links.map((l) => ({ ...l })),
  });
  return { ...graph, svgHeight, chartWidth, columnCount };
}

/**
 * Exclusive right-lane + 1D vertical-relaxation label layout:
 * - Every column places its labels in the whitespace immediately to the RIGHT of its bars so
 *   adjacent columns never contend for the same gap.
 * - Truncates labels to fit strictly within the exclusive lane width (`nextCol.x0 - col.x1`).
 * - Runs a 2-pass top-to-bottom 1D vertical relaxation solver so clustered bottom/leaf nodes
 *   spread cleanly without overlap instead of being hidden prematurely.
 */
export function computeSankeyLabelLayouts(
  nodes: SankeyNodeDatum[],
  chartWidth: number,
  svgHeight: number,
  priorityNodeIds: Set<string> = new Set(),
): Map<string, SankeyLabelLayout> {
  const result = new Map<string, SankeyLabelLayout>();
  if (nodes.length === 0) return result;

  const nodesByLevel = new Map<number, SankeyNodeDatum[]>();
  for (const n of nodes) {
    const lvl = n.level ?? 0;
    const arr = nodesByLevel.get(lvl) ?? [];
    arr.push(n);
    nodesByLevel.set(lvl, arr);
  }

  const sortedLevels = Array.from(nodesByLevel.keys()).sort((a, b) => a - b);
  const minX0ByLevel = new Map<number, number>();
  for (const lvl of sortedLevels) {
    const col = nodesByLevel.get(lvl) ?? [];
    minX0ByLevel.set(lvl, Math.min(...col.map((n) => n.x0 ?? chartWidth)));
  }

  const topBound = 12;
  const bottomBound = Math.max(topBound + 40, svgHeight - 12);
  const usableH = bottomBound - topBound;
  const gap = 6;
  const fullH = 34;
  const compactH = 20;

  for (let lvlIdx = 0; lvlIdx < sortedLevels.length; lvlIdx += 1) {
    const lvl = sortedLevels[lvlIdx] ?? 0;
    const colNodes = nodesByLevel.get(lvl) ?? [];
    const nextLvl = sortedLevels[lvlIdx + 1];
    const nextColMinX0 = nextLvl !== undefined ? minX0ByLevel.get(nextLvl) : undefined;

    const neededFull = colNodes.length * fullH + Math.max(0, colNodes.length - 1) * gap;
    const neededCompact = colNodes.length * compactH + Math.max(0, colNodes.length - 1) * gap;
    const useCompactCol = neededFull > usableH;
    const maxCompactVisible = Math.max(1, Math.floor((usableH + gap) / (compactH + gap)));

    const hiddenIds = new Set<string>();
    if (neededCompact > usableH && colNodes.length > maxCompactVisible) {
      const dropRanked = [...colNodes].sort((a, b) => {
        const aPri = priorityNodeIds.has(a.id) ? 1 : 0;
        const bPri = priorityNodeIds.has(b.id) ? 1 : 0;
        if (aPri !== bPri) return aPri - bPri;
        return (a.value ?? 0) - (b.value ?? 0);
      });
      const toHideCount = colNodes.length - maxCompactVisible;
      for (let i = 0; i < toHideCount; i += 1) {
        const candidate = dropRanked[i];
        if (candidate && !priorityNodeIds.has(candidate.id)) {
          hiddenIds.add(candidate.id);
        }
      }
    }

    const visibleNodes = colNodes
      .filter((n) => !hiddenIds.has(n.id))
      .sort((a, b) => ((a.y0 ?? 0) + (a.y1 ?? 0)) / 2 - ((b.y0 ?? 0) + (b.y1 ?? 0)) / 2);

    const slotH = useCompactCol ? compactH : fullH;
    const halfH = slotH / 2;
    const minSpacing = halfH + gap + halfH;
    const relaxedY = visibleNodes.map((node) => {
      const midY = ((node.y0 ?? 0) + (node.y1 ?? 0)) / 2;
      return Math.max(topBound + halfH, Math.min(bottomBound - halfH, midY));
    });

    // Forward pass: resolve downward overlaps
    for (let i = 1; i < relaxedY.length; i += 1) {
      const prevY = relaxedY[i - 1] ?? topBound + halfH;
      const curY = relaxedY[i] ?? prevY;
      const minY = prevY + minSpacing;
      if (curY < minY) {
        relaxedY[i] = minY;
      }
    }

    // Backward pass: keep bottom inside bounds and push upwards cleanly
    if (relaxedY.length > 0) {
      const last = relaxedY.length - 1;
      const lastY = relaxedY[last] ?? bottomBound - halfH;
      if (lastY > bottomBound - halfH) {
        relaxedY[last] = bottomBound - halfH;
      }
      for (let i = last - 1; i >= 0; i -= 1) {
        const nextY = relaxedY[i + 1] ?? bottomBound - halfH;
        const curY = relaxedY[i] ?? nextY;
        const maxY = nextY - minSpacing;
        if (curY > maxY) {
          relaxedY[i] = maxY;
        }
      }
      // Final top clamp pass
      if ((relaxedY[0] ?? topBound + halfH) < topBound + halfH) {
        relaxedY[0] = topBound + halfH;
        for (let i = 1; i < relaxedY.length; i += 1) {
          const prevY = relaxedY[i - 1] ?? topBound + halfH;
          const curY = relaxedY[i] ?? prevY;
          const minY = prevY + minSpacing;
          if (curY < minY) {
            relaxedY[i] = minY;
          }
        }
      }
    }

    const visibleYById = new Map<string, number>();
    visibleNodes.forEach((n, idx) => {
      const val = relaxedY[idx];
      if (val !== undefined) {
        visibleYById.set(n.id, val);
      }
    });

    for (const node of colNodes) {
      const x1 = node.x1 ?? 0;
      const midY = ((node.y0 ?? 0) + (node.y1 ?? 0)) / 2;
      const labelX = x1 + 8;
      const availPx =
        nextColMinX0 !== undefined
          ? Math.max(76, nextColMinX0 - labelX - 10)
          : Math.max(120, chartWidth - labelX - 8);
      const maxChars = Math.max(10, Math.floor(availPx / 6.4));
      const isHidden = hiddenIds.has(node.id);
      const chosenY = visibleYById.get(node.id) ?? Math.max(topBound + halfH, Math.min(bottomBound - halfH, midY));

      result.set(node.id, {
        x: labelX,
        y: chosenY,
        barMidY: midY,
        textAnchor: 'start',
        displayName: truncateLabel(node.name, maxChars),
        compact: useCompactCol,
        hidden: isHidden,
        maxWidth: availPx,
      });
    }
  }

  return result;
}
