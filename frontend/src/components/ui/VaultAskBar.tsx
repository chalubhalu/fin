import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ExternalLink, FileText, MessageSquareText, Search, Sparkles } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { documentPageHref } from '../widgets/TaxPacketViewer';
import {
  DocumentAskResponseSchema,
  type DocumentAskResponse,
  type DocumentCategory,
  type ViewScope,
} from '../../types/api';
import { Button } from './Button';
import { DocumentPreviewModal } from './DocumentPreviewModal';
import { TextInput } from './TextInput';

export function VaultAskBar({
  scope,
  category,
  onSelectDocument,
}: {
  scope: ViewScope;
  category?: DocumentCategory | null;
  onSelectDocument?: (docId: string) => void;
}) {
  const [query, setQuery] = useState('');
  const [result, setResult] = useState<DocumentAskResponse | null>(null);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const askMutation = useMutation({
    mutationFn: (q: string) =>
      apiRequest('/api/v1/documents/ask', {
        method: 'POST',
        body: {
          query: q,
          scope,
          category: category ?? null,
          top_k: 5,
        },
        schema: DocumentAskResponseSchema,
      }),
    onSuccess: (res) => {
      setError(null);
      setResult(res);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Search failed.'),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;
    askMutation.mutate(trimmed);
  };

  return (
    <section
      data-testid="vault-ask-bar"
      className="rounded-[14px] border p-4 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h3 className="text-sm font-semibold">Ask Your Financial Vault (Local Encrypted RAG)</h3>
            <p className="text-[11px]" style={{ color: 'var(--text-secondary)' }}>
              100% local BM25 search across SQLCipher-encrypted documents &amp; your notes — zero external LLM calls
            </p>
          </div>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-wrap gap-2">
        <div className="flex-1 min-w-[220px]">
          <TextInput
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. What was my YTD 401k contribution or any tax hints?"
            data-testid="vault-ask-input"
          />
        </div>
        <Button
          type="submit"
          variant="primary"
          loading={askMutation.isPending}
          data-testid="vault-ask-submit"
        >
          <Search className="h-3.5 w-3.5" />
          <span>Ask Vault</span>
        </Button>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
        >
          {error}
        </div>
      )}

      {result && (
        <div
          data-testid="vault-ask-result"
          className="rounded-xl border p-3.5 space-y-3 text-xs"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div className="leading-relaxed" style={{ color: 'var(--text-primary)' }}>
            {result.answer}
          </div>

          {result.citations.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                Citations ({result.citations.length})
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {result.citations.map((c, idx) => (
                  <button
                    key={`${c.document_id}-${idx}`}
                    type="button"
                    onClick={() => {
                      setPreviewDocId(c.document_id);
                      onSelectDocument?.(c.document_id);
                    }}
                    className="text-left rounded-lg border p-2.5 space-y-1 cursor-pointer hover:opacity-90"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold flex items-center gap-1.5 truncate">
                        {c.is_user_note ? (
                          <MessageSquareText className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                        ) : (
                          <FileText className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-muted)' }} />
                        )}
                        <span className="truncate">{c.title}</span>
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0"
                          style={{
                            backgroundColor: c.is_user_note ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                            color: c.is_user_note ? 'var(--brand-primary)' : 'var(--text-secondary)',
                          }}
                        >
                          v{c.version_number} ·{' '}
                          {c.is_user_note ? 'User Note' : (c.citation_label || c.section_label)}
                        </span>
                        {c.page_start && (
                          <a
                            href={documentPageHref(c.document_id, c.page_start)}
                            target="_blank"
                            rel="noopener noreferrer"
                            onClick={(e) => e.stopPropagation()}
                            className="inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[10px] font-medium hover:underline"
                            style={{ color: 'var(--brand-primary)' }}
                          >
                            <span>p.{c.page_start}</span>
                            <ExternalLink className="h-2.5 w-2.5" />
                          </a>
                        )}
                      </div>
                    </div>
                    <p className="text-[11px] line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
                      {c.snippet}
                    </p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      <DocumentPreviewModal documentId={previewDocId} onClose={() => setPreviewDocId(null)} />
    </section>
  );
}
