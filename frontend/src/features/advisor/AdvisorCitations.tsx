import { ArrowUpRight, Database, FileText, X } from 'lucide-react';
import type { AdvisorCitation } from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';

export const ADVISOR_ROUTE_MAP: Record<string, NavRoute> = {
  '/portfolio': 'portfolio',
  '/tax': 'tax',
  '/cashflow': 'cashflow',
  '/forecast': 'forecast',
  '/transactions': 'transactions',
  '/accounts': 'accounts',
  '/documents': 'documents',
  '/credit': 'credit',
  '/checklist': 'checklist',
  '/strategies': 'strategies',
};

const ROUTE_LABEL_MAP: Record<string, string> = {
  '/portfolio': 'Open Portfolio',
  '/tax': 'Open Taxes',
  '/cashflow': 'Open Cashflow',
  '/forecast': 'Open Plan',
  '/accounts': 'Open Accounts',
  '/documents': 'Open Vault',
  '/transactions': 'Open Transactions',
  '/checklist': 'Open Checklist',
};

export function CitationPopover({
  citation,
  onClose,
  onOpenDocument,
  onNavigate,
}: {
  citation: AdvisorCitation;
  onClose: () => void;
  onOpenDocument: (documentId: string) => void;
  onNavigate: (route: NavRoute) => void;
}) {
  const isLedger =
    citation.source_kind === 'ledger' || !citation.document_id;
  const targetRoute = citation.route ? ADVISOR_ROUTE_MAP[citation.route] : undefined;

  return (
    <div
      data-testid="advisor-citation-popover"
      className="mt-2 rounded-xl border p-3 text-xs space-y-2 shadow-sm"
      style={{
        borderColor: 'var(--border-strong)',
        backgroundColor: 'var(--bg-surface)',
      }}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <span
            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0"
            style={{
              backgroundColor: isLedger ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
              color: isLedger ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            {isLedger ? <Database className="h-3 w-3" /> : <FileText className="h-3 w-3" />}
            <span>{isLedger ? 'Live Ledger' : 'Vault Doc'}</span>
          </span>
          <span className="font-semibold truncate">{citation.title}</span>
          {citation.section_label && (
            <span className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
              · {citation.section_label}
            </span>
          )}
        </div>
        <button
          type="button"
          aria-label="Close citation preview"
          onClick={onClose}
          className="p-0.5 rounded cursor-pointer shrink-0"
          style={{ color: 'var(--text-muted)' }}
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {citation.snippet && (
        <p
          className="text-[11px] leading-relaxed rounded-lg px-2.5 py-2 border"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          {citation.snippet}
        </p>
      )}

      <div className="flex items-center justify-end gap-2">
        {citation.document_id ? (
          <button
            type="button"
            data-testid="citation-open-document"
            onClick={() => onOpenDocument(citation.document_id!)}
            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
            style={{
              borderColor: 'var(--brand-primary)',
              backgroundColor: 'var(--brand-subtle)',
              color: 'var(--brand-primary)',
            }}
          >
            <span>Open Document</span>
            <ArrowUpRight className="h-3 w-3" />
          </button>
        ) : targetRoute ? (
          <button
            type="button"
            data-testid="citation-open-route"
            onClick={() => onNavigate(targetRoute)}
            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
            style={{
              borderColor: 'var(--brand-primary)',
              backgroundColor: 'var(--brand-subtle)',
              color: 'var(--brand-primary)',
            }}
          >
            <span>{ROUTE_LABEL_MAP[citation.route ?? ''] ?? `Open ${targetRoute}`}</span>
            <ArrowUpRight className="h-3 w-3" />
          </button>
        ) : null}
      </div>
    </div>
  );
}

export function AdvisorSourceStrip({
  citations,
  activeIdx,
  onSelect,
}: {
  citations: AdvisorCitation[];
  activeIdx: number | null;
  onSelect: (index: number) => void;
}) {
  if (citations.length === 0) return null;

  return (
    <div
      data-testid="advisor-source-strip"
      className="flex flex-wrap items-center gap-1.5 pt-1"
    >
      {citations.map((c, i) => {
        const idx = c.index ?? i + 1;
        const active = activeIdx === idx;
        return (
          <button
            key={`${idx}-${c.title}`}
            type="button"
            data-testid={`source-pill-${idx}`}
            onClick={() => onSelect(idx)}
            className="inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium cursor-pointer transition-colors"
            style={{
              borderColor: active ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: active ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
              color: active ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <span
              className="inline-flex items-center justify-center h-3.5 min-w-[14px] px-1 rounded-full text-[10px] font-semibold"
              style={{
                backgroundColor: active ? 'var(--brand-primary)' : 'var(--bg-surface)',
                color: active ? '#fff' : 'var(--text-primary)',
              }}
            >
              {idx}
            </span>
            <span className="max-w-[160px] truncate">{c.title}</span>
          </button>
        );
      })}
    </div>
  );
}
