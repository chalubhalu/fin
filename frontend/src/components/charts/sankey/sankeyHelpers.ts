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
}

export interface SankeyLinkDatum {
  source: number;
  target: number;
  value: number;
  flowType?: string | null;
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

export function buildSankeyGraph(nodes: SankeyNodeDatum[], links: SankeyLinkDatum[]) {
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
