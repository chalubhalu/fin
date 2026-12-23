import { useMemo, useState } from 'react';
import { ChevronDown, ExternalLink, FileText, Sparkles } from 'lucide-react';
import type { TaxPacketInsight, TaxSubDocument } from '../../types/api';
import { formatBpsPercent } from '../../lib/money';
import { SensitiveValue } from '../ui/SensitiveValue';

export type SubDocFilter =
  | 'all'
  | 'federal_return'
  | 'state_return'
  | 'income_forms'
  | 'portfolio_deductions';

const FILTER_TABS: { id: SubDocFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'federal_return', label: 'Federal' },
  { id: 'state_return', label: 'State' },
  { id: 'income_forms', label: 'W-2 / 1099' },
  { id: 'portfolio_deductions', label: 'Portfolio & Deductions' },
];

const LABEL_UPPER_TOKENS = new Set(['agi', 'ca', 'niit', 'rsu', 'hsa', 'ira', 'w2', 'ftb', 'irs']);

export function formatTaxMetricLabel(rawKey: string): string {
  const cleaned = rawKey.replace(/_minor$/, '').replace(/_bps$/, '');
  return cleaned
    .split('_')
    .filter(Boolean)
    .map((part) =>
      LABEL_UPPER_TOKENS.has(part.toLowerCase())
        ? part.toUpperCase()
        : part.charAt(0).toUpperCase() + part.slice(1),
    )
    .join(' ');
}

export function renderTaxMetricValue(
  key: string,
  value: number | string | null | undefined,
) {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'number') {
    if (key.endsWith('_minor')) {
      return <SensitiveValue kind="money" amountMinor={value} showCents={false} />;
    }
    if (key.endsWith('_bps')) {
      return <span>{formatBpsPercent(value, false)}</span>;
    }
    return <span>{value.toLocaleString()}</span>;
  }
  return <span>{String(value)}</span>;
}

export function documentPageHref(docId: string, pageStart?: number | null): string {
  const page = pageStart && pageStart > 0 ? `#page=${pageStart}` : '';
  return `/api/v1/documents/${encodeURIComponent(docId)}/content${page}`;
}

function matchesSubDocFilter(sub: TaxSubDocument, filter: SubDocFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'federal_return') return sub.category_group === 'federal_return';
  if (filter === 'state_return') return sub.category_group === 'state_return';
  if (filter === 'income_forms') return sub.category_group === 'income_forms';
  return (
    sub.category_group === 'portfolio_tax' ||
    sub.category_group === 'deductions_credits'
  );
}

export function TaxPacketInsightsList({
  documentId,
  insights,
  onOpenDocument,
}: {
  documentId: string;
  insights: TaxPacketInsight[];
  onOpenDocument?: (docId: string, pageStart?: number | null) => void;
}) {
  if (insights.length === 0) return null;

  return (
    <div className="space-y-2">
      <div
        className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider"
        style={{ color: 'var(--text-muted)' }}
      >
        <Sparkles className="h-3.5 w-3.5" style={{ color: 'var(--brand-primary)' }} />
        <span>Key Insights</span>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
        {insights.map((ins) => {
          const toneStyle =
            ins.tone === 'positive'
              ? { bg: 'var(--fin-gain-bg)', color: 'var(--fin-gain)' }
              : ins.tone === 'warning'
                ? { bg: 'var(--status-stale-bg)', color: 'var(--status-stale)' }
                : { bg: 'var(--brand-subtle)', color: 'var(--brand-primary)' };
          return (
            <div
              key={ins.id}
              data-testid={`tax-insight-${ins.id}`}
              className="rounded-xl border p-3 text-xs space-y-1.5"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                  {ins.title}
                </span>
                {ins.citation_label && (
                  <a
                    href={documentPageHref(documentId, ins.page_start ?? 1)}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid={`insight-citation-${ins.id}`}
                    onClick={(e) => {
                      if (!onOpenDocument) return;
                      e.preventDefault();
                      onOpenDocument(documentId, ins.page_start ?? 1);
                    }}
                    className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold hover:opacity-85"
                    style={{
                      backgroundColor: toneStyle.bg,
                      color: toneStyle.color,
                    }}
                  >
                    <span>{ins.citation_label}</span>
                    <ExternalLink className="h-2.5 w-2.5" />
                  </a>
                )}
              </div>
              <p className="leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                {ins.detail}
              </p>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function TaxSubDocumentsList({
  documentId,
  subDocuments,
  compact = false,
  defaultExpanded = true,
  onOpenDocument,
}: {
  documentId: string;
  subDocuments: TaxSubDocument[];
  compact?: boolean;
  defaultExpanded?: boolean;
  onOpenDocument?: (docId: string, pageStart?: number | null) => void;
}) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [filter, setFilter] = useState<SubDocFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedExcerpts, setExpandedExcerpts] = useState<Record<string, boolean>>({});

  const categoryCounts = useMemo(
    () => ({
      federal_return: subDocuments.filter((s) => s.category_group === 'federal_return').length,
      state_return: subDocuments.filter((s) => s.category_group === 'state_return').length,
      income_forms: subDocuments.filter((s) => s.category_group === 'income_forms').length,
      portfolio_deductions: subDocuments.filter(
        (s) => s.category_group === 'portfolio_tax' || s.category_group === 'deductions_credits',
      ).length,
    }),
    [subDocuments],
  );

  const visibleSubDocs = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return subDocuments.filter((s) => {
      if (!matchesSubDocFilter(s, filter)) return false;
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.form_type.toLowerCase().includes(q) ||
        (s.issuer ?? '').toLowerCase().includes(q) ||
        s.citation_label.toLowerCase().includes(q)
      );
    });
  }, [subDocuments, filter, searchQuery]);

  if (subDocuments.length === 0) return null;

  if (!expanded) {
    return (
      <div
        data-testid="tax-subdocs-collapsed-summary"
        className="rounded-xl border px-3.5 py-3 flex flex-wrap items-center justify-between gap-3 text-xs"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        <div className="space-y-1.5">
          <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
            {subDocuments.length} supporting sub-documents identified
          </div>
          <div className="flex flex-wrap gap-1.5 text-[11px]">
            {categoryCounts.federal_return > 0 && (
              <span
                className="rounded-full px-2 py-0.5 border"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                Federal ({categoryCounts.federal_return})
              </span>
            )}
            {categoryCounts.state_return > 0 && (
              <span
                className="rounded-full px-2 py-0.5 border"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                State ({categoryCounts.state_return})
              </span>
            )}
            {categoryCounts.income_forms > 0 && (
              <span
                className="rounded-full px-2 py-0.5 border"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                W-2 / 1099 ({categoryCounts.income_forms})
              </span>
            )}
            {categoryCounts.portfolio_deductions > 0 && (
              <span
                className="rounded-full px-2 py-0.5 border"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                Portfolio &amp; Deductions ({categoryCounts.portfolio_deductions})
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          data-testid="expand-tax-subdocs-btn"
          onClick={() => setExpanded(true)}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold cursor-pointer hover:opacity-85"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-surface)',
            color: 'var(--brand-primary)',
          }}
        >
          <span>Inspect All {subDocuments.length} Sub-Documents</span>
          <ChevronDown className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-3" data-testid="tax-subdocs-expanded-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div
            className="text-[11px] font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            Identified Sub-Documents ({subDocuments.length})
          </div>
          {!defaultExpanded && (
            <button
              type="button"
              data-testid="collapse-tax-subdocs-btn"
              onClick={() => setExpanded(false)}
              className="rounded-md border px-2 py-0.5 text-[11px] font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              Collapse
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5" data-testid="tax-subdoc-filters">
          {FILTER_TABS.map((tab) => {
            const active = filter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                className="rounded-full px-2.5 py-0.5 text-[11px] font-medium cursor-pointer transition-colors"
                style={
                  active
                    ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                    : { backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }
                }
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {!compact && (
        <input
          type="search"
          data-testid="tax-subdoc-search"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search forms, issuers, or citations…"
          className="w-full sm:max-w-xs rounded-lg border px-3 py-1.5 text-xs"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-surface)',
            color: 'var(--text-primary)',
          }}
        />
      )}

      <div className={compact ? 'space-y-2' : 'grid grid-cols-1 md:grid-cols-2 gap-3'}>
        {visibleSubDocs.map((sub) => {
          const metricEntries = Object.entries(sub.key_metrics ?? {}).filter(
            ([, v]) => v !== null && v !== undefined && v !== '',
          );
          const excerptOpen = !!expandedExcerpts[sub.sub_doc_id];
          const pageLabel =
            sub.page_start === sub.page_end
              ? `p. ${sub.page_start}`
              : `pp. ${sub.page_start}–${sub.page_end}`;

          return (
            <div
              key={sub.sub_doc_id}
              data-testid={`tax-subdoc-${sub.sub_doc_id}`}
              className="rounded-xl border p-3 text-xs space-y-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface)',
              }}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-0.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                    <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                      {sub.title}
                    </span>
                    {sub.issuer && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        {sub.issuer}
                      </span>
                    )}
                  </div>
                  <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                    {sub.citation_label} · {pageLabel}
                  </div>
                </div>

                <a
                  href={documentPageHref(documentId, sub.page_start)}
                  target="_blank"
                  rel="noopener noreferrer"
                  data-testid={`open-subdoc-page-${sub.sub_doc_id}`}
                  onClick={(e) => {
                    if (!onOpenDocument) return;
                    e.preventDefault();
                    onOpenDocument(documentId, sub.page_start);
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium shrink-0 hover:opacity-85"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    color: 'var(--brand-primary)',
                  }}
                >
                  <span>Open Page</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>

              {metricEntries.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {metricEntries.map(([k, v]) => (
                    <span
                      key={k}
                      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] tabular-nums"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      <span>{formatTaxMetricLabel(k)}:</span>
                      <strong style={{ color: 'var(--text-primary)' }}>
                        {renderTaxMetricValue(k, v)}
                      </strong>
                    </span>
                  ))}
                </div>
              )}

              {sub.excerpt && (
                <div>
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedExcerpts((prev) => ({
                        ...prev,
                        [sub.sub_doc_id]: !excerptOpen,
                      }))
                    }
                    className="inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    <ChevronDown
                      className={`h-3 w-3 transition-transform ${excerptOpen ? 'rotate-180' : ''}`}
                    />
                    <span>{excerptOpen ? 'Hide excerpt' : 'Show excerpt'}</span>
                  </button>
                  {excerptOpen && (
                    <p
                      className="mt-1.5 rounded-lg p-2 text-[11px] leading-relaxed font-mono"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {sub.excerpt}
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {visibleSubDocs.length === 0 && (
        <div
          className="rounded-lg border border-dashed p-4 text-center text-xs"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
        >
          No sub-documents match this category filter.
        </div>
      )}
    </div>
  );
}
