import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, FileText, Search, X } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { DocumentPreviewResponseSchema } from '../../types/api';
import { SegmentedControl } from './SegmentedControl';

const NUMERIC_CELL_RE = /^[+-]?\$?[\d,]+(?:\.\d+)?%?$/;

/** Parse RFC-4180 CSV/TSV text into rows of cells, handling BOM, quoted delimiters, escaped quotes, and CRLF/LF. */
export function parseCsvRows(raw: string, delimiter = ','): string[][] {
  const input = raw.startsWith('\uFEFF') ? raw.slice(1) : raw;
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i] ?? '';
    if (inQuotes) {
      if (ch === '"') {
        if (input[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        cell += ch;
      }
      continue;
    }

    if (ch === '"') {
      inQuotes = true;
    } else if (ch === delimiter) {
      row.push(cell);
      cell = '';
    } else if (ch === '\r' || ch === '\n') {
      if (ch === '\r' && input[i + 1] === '\n') {
        i += 1;
      }
      row.push(cell);
      cell = '';
      if (row.length > 1 || (row[0] ?? '') !== '') {
        rows.push(row);
      }
      row = [];
    } else {
      cell += ch;
    }
  }

  if (cell.length > 0 || row.length > 0) {
    row.push(cell);
    if (row.length > 1 || (row[0] ?? '') !== '') {
      rows.push(row);
    }
  }

  return rows;
}

function isNumericCell(value: string): boolean {
  const trimmed = value.trim();
  return trimmed.length > 0 && NUMERIC_CELL_RE.test(trimmed);
}

export function DocumentPreviewModal({
  documentId,
  onClose,
}: {
  documentId: string | null;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<'rendered' | 'extracted' | 'notes'>('rendered');
  const [csvFilter, setCsvFilter] = useState('');

  const query = useQuery({
    queryKey: ['documents', 'preview', documentId],
    queryFn: () =>
      apiRequest(`/api/v1/documents/${documentId}/preview`, {
        schema: DocumentPreviewResponseSchema,
      }),
    enabled: !!documentId,
  });

  const doc = query.data;
  const rawExt = (doc?.file_ext ?? '').trim().toLowerCase();
  const ext = rawExt && !rawExt.startsWith('.') ? `.${rawExt}` : rawExt;
  const mime = (doc?.mime_type ?? '').toLowerCase();
  const isPdf = ext === '.pdf' || mime === 'application/pdf';
  const isImage =
    ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp'].includes(ext) ||
    mime.startsWith('image/');
  const isBinaryOffice =
    ['.xlsx', '.xls', '.docx', '.pptx', '.zip', '.heic'].includes(ext) ||
    mime.startsWith('application/vnd.openxmlformats') ||
    mime === 'application/msword' ||
    mime === 'application/vnd.ms-excel' ||
    mime === 'application/zip';
  const isTsv = ext === '.tsv' || mime.includes('tab-separated-values');
  const isCsv = ext === '.csv' || mime.includes('text/csv') || isTsv;
  const isJson = ext === '.json' || mime === 'application/json' || mime.endsWith('+json');
  const isHtml = ext === '.html' || ext === '.htm' || mime.includes('text/html');
  const contentUrl = documentId ? `/api/v1/documents/${documentId}/content` : '';

  const textContentQuery = useQuery({
    queryKey: ['documents', 'content-text', documentId],
    queryFn: async () => {
      const res = await fetch(contentUrl, { credentials: 'include' });
      if (!res.ok) {
        throw new Error(`Failed to load document content (${res.status})`);
      }
      return res.text();
    },
    enabled: !!documentId && !!doc?.has_raw_file && !isPdf && !isImage && !isBinaryOffice,
  });

  const fallbackChunksText = useMemo(() => {
    if (!doc) return '';
    const docText = doc.chunks
      .filter((c) => c.source_type === 'document_text')
      .map((c) => c.content)
      .join('\n');
    return docText || doc.chunks.map((c) => c.content).join('\n\n');
  }, [doc]);

  const resolvedText = doc?.has_raw_file ? (textContentQuery.data ?? '') : fallbackChunksText;
  const prettyJsonText = useMemo(() => {
    if (!isJson || !resolvedText) return '';
    try {
      return JSON.stringify(JSON.parse(resolvedText), null, 2);
    } catch {
      return resolvedText;
    }
  }, [isJson, resolvedText]);
  const csvRows = useMemo(
    () => (isCsv && resolvedText ? parseCsvRows(resolvedText, isTsv ? '\t' : ',') : []),
    [isCsv, isTsv, resolvedText],
  );
  const csvHeaders = csvRows[0] ?? [];
  const csvBodyRows = csvRows.slice(1);
  const csvColCount = useMemo(
    () => Math.max(csvHeaders.length, ...csvBodyRows.map((r) => r.length), 0),
    [csvHeaders, csvBodyRows],
  );
  const normalizedFilter = csvFilter.trim().toLowerCase();
  const filteredCsvRows = useMemo(
    () =>
      normalizedFilter
        ? csvBodyRows.filter((row) =>
            row.some((cell) => cell.toLowerCase().includes(normalizedFilter)),
          )
        : csvBodyRows,
    [csvBodyRows, normalizedFilter],
  );

  if (!documentId) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Document Preview"
      data-testid="document-preview-modal"
    >
      <div
        className="w-full max-w-4xl max-h-[90vh] flex flex-col rounded-[14px] border overflow-hidden"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div
          className="px-5 py-3.5 border-b flex flex-wrap items-center justify-between gap-3"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center gap-2 min-w-0">
            <FileText className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
            <div className="min-w-0">
              <h3 className="text-sm font-semibold truncate">{doc?.title ?? 'Loading document…'}</h3>
              {doc && (
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  v{doc.version_number} · {doc.document_date} · {doc.filename}
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <SegmentedControl
              ariaLabel="Document preview tab"
              value={tab}
              onChange={setTab}
              options={[
                { value: 'rendered', label: 'Rendered' },
                { value: 'extracted', label: 'Extracted Text' },
                { value: 'notes', label: `Notes (${doc?.notes.length ?? 0})` },
              ]}
            />
            {doc?.has_raw_file && (
              <a
                href={contentUrl}
                download={doc.filename}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                <Download className="h-3.5 w-3.5" />
                <span>Download</span>
              </a>
            )}
            <button
              type="button"
              onClick={onClose}
              aria-label="Close preview"
              className="p-1.5 rounded-lg cursor-pointer"
              style={{ color: 'var(--text-muted)' }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {query.isLoading ? (
            <div className="h-[420px] flex items-center justify-center text-xs" style={{ color: 'var(--text-muted)' }}>
              Decrypting document from SQLCipher vault…
            </div>
          ) : query.isError ? (
            <div
              role="alert"
              className="rounded-lg p-3 text-xs font-medium flex items-center justify-between gap-3"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              <span>
                {query.error instanceof Error
                  ? query.error.message
                  : 'Failed to load document preview.'}
              </span>
              <button
                type="button"
                onClick={() => void query.refetch()}
                className="rounded-md border px-2.5 py-1 text-xs font-semibold cursor-pointer shrink-0"
                style={{
                  borderColor: 'var(--status-error)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--status-error)',
                }}
              >
                Retry
              </button>
            </div>
          ) : doc ? (
            <>
              {tab === 'rendered' && (
                isPdf ? (
                  doc.has_raw_file ? (
                    <iframe
                      src={contentUrl}
                      title={doc.title}
                      className="w-full h-[65vh] rounded-xl border"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    />
                  ) : (
                    <div className="space-y-3">
                      <div
                        className="rounded-lg px-3 py-2 text-xs"
                        style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                      >
                        Original binary file was not stored for this legacy upload — showing encrypted extracted text below.
                      </div>
                      <pre
                        className="whitespace-pre-wrap rounded-xl border p-4 text-xs font-mono leading-relaxed"
                        style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                      >
                        {fallbackChunksText || 'No text extracted.'}
                      </pre>
                    </div>
                  )
                ) : isImage ? (
                  doc.has_raw_file ? (
                    <div className="flex justify-center">
                      <img
                        src={contentUrl}
                        alt={doc.title}
                        data-testid="image-preview-img"
                        className="max-h-[65vh] mx-auto rounded-xl object-contain border"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      />
                    </div>
                  ) : (
                    <pre
                      className="whitespace-pre-wrap rounded-xl border p-4 text-xs font-mono leading-relaxed"
                      style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                    >
                      {fallbackChunksText || 'No image preview available.'}
                    </pre>
                  )
                ) : isBinaryOffice ? (
                  <div className="space-y-3">
                    <div
                      className="rounded-lg px-3 py-2 text-xs"
                      style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                    >
                      Showing extracted text preview — click Download for the original file.
                    </div>
                    <pre
                      data-testid="binary-fallback-pre"
                      className="whitespace-pre-wrap rounded-xl border p-4 text-xs font-mono leading-relaxed max-h-[60vh] overflow-auto"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      {fallbackChunksText || 'No text extracted — click Download to open the original file.'}
                    </pre>
                  </div>
                ) : doc.has_raw_file && textContentQuery.isLoading ? (
                  <div className="h-[360px] flex items-center justify-center text-xs" style={{ color: 'var(--text-muted)' }}>
                    Decrypting document content…
                  </div>
                ) : doc.has_raw_file && textContentQuery.isError ? (
                  <div
                    role="alert"
                    className="rounded-lg p-3 text-xs font-medium flex items-center justify-between gap-3"
                    style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
                  >
                    <span>
                      {textContentQuery.error instanceof Error
                        ? textContentQuery.error.message
                        : 'Failed to load document content.'}
                    </span>
                    <button
                      type="button"
                      onClick={() => void textContentQuery.refetch()}
                      className="rounded-md border px-2.5 py-1 text-xs font-semibold cursor-pointer shrink-0"
                      style={{
                        borderColor: 'var(--status-error)',
                        backgroundColor: 'var(--bg-surface)',
                        color: 'var(--status-error)',
                      }}
                    >
                      Retry
                    </button>
                  </div>
                ) : isCsv ? (
                  csvRows.length === 0 ? (
                    <div
                      className="rounded-xl border p-6 text-center text-xs"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
                    >
                      No tabular rows found in CSV.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span
                          className="inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-medium tabular-nums"
                          style={{
                            backgroundColor: 'var(--bg-surface-subtle)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          {filteredCsvRows.length} {filteredCsvRows.length === 1 ? 'row' : 'rows'}
                          {normalizedFilter ? ` (of ${csvBodyRows.length})` : ''} · {csvColCount}{' '}
                          {csvColCount === 1 ? 'column' : 'columns'}
                        </span>
                        <div className="relative w-full sm:w-64">
                          <Search
                            className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
                            style={{ color: 'var(--text-muted)' }}
                          />
                          <input
                            type="search"
                            value={csvFilter}
                            onChange={(e) => setCsvFilter(e.target.value)}
                            placeholder="Filter rows…"
                            aria-label="Filter rows"
                            className="w-full rounded-lg border pl-8 pr-3 py-1.5 text-xs outline-none"
                            style={{
                              backgroundColor: 'var(--bg-surface)',
                              borderColor: 'var(--border-subtle)',
                              color: 'var(--text-primary)',
                            }}
                          />
                        </div>
                      </div>

                      <div
                        className="max-h-[60vh] overflow-auto rounded-xl border"
                        style={{
                          borderColor: 'var(--border-subtle)',
                          backgroundColor: 'var(--bg-surface)',
                        }}
                      >
                        <table
                          className="w-full border-collapse text-xs"
                          data-testid="csv-preview-table"
                        >
                          <thead
                            className="sticky top-0 z-10"
                            style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
                          >
                            <tr>
                              {Array.from({ length: csvColCount }, (_, colIdx) => (
                                <th
                                  key={colIdx}
                                  className="px-3 py-2 text-left font-semibold whitespace-nowrap border-b"
                                  style={{
                                    borderColor: 'var(--border-subtle)',
                                    color: 'var(--text-primary)',
                                  }}
                                >
                                  {csvHeaders[colIdx] || `Column ${colIdx + 1}`}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {filteredCsvRows.length === 0 ? (
                              <tr>
                                <td
                                  colSpan={csvColCount}
                                  className="px-3 py-6 text-center text-xs"
                                  style={{ color: 'var(--text-muted)' }}
                                >
                                  No rows match “{csvFilter}”.
                                </td>
                              </tr>
                            ) : (
                              filteredCsvRows.map((row, rowIdx) => (
                                <tr
                                  key={rowIdx}
                                  style={{
                                    backgroundColor:
                                      rowIdx % 2 === 1 ? 'var(--bg-surface-subtle)' : 'transparent',
                                  }}
                                >
                                  {Array.from({ length: csvColCount }, (_, colIdx) => {
                                    const rawCell = row[colIdx] ?? '';
                                    const isEmpty = rawCell.trim() === '';
                                    const numeric = isNumericCell(rawCell);
                                    return (
                                      <td
                                        key={colIdx}
                                        className={`px-3 py-1.5 whitespace-nowrap border-b ${
                                          numeric ? 'text-right tabular-nums font-mono' : 'text-left'
                                        }`}
                                        style={{
                                          borderColor: 'var(--border-subtle)',
                                          color: isEmpty ? 'var(--text-muted)' : 'var(--text-primary)',
                                        }}
                                      >
                                        {isEmpty ? '—' : rawCell}
                                      </td>
                                    );
                                  })}
                                </tr>
                              ))
                            )}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )
                ) : isHtml ? (
                  <iframe
                    sandbox=""
                    srcDoc={resolvedText}
                    title={doc.title}
                    data-testid="html-preview-iframe"
                    className="w-full h-[65vh] rounded-xl border bg-white"
                    style={{ borderColor: 'var(--border-subtle)' }}
                  />
                ) : isJson ? (
                  <pre
                    className="whitespace-pre-wrap rounded-xl border p-4 text-xs font-mono leading-relaxed max-h-[60vh] overflow-auto"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--text-primary)',
                    }}
                    data-testid="json-preview-pre"
                  >
                    {prettyJsonText || 'No JSON content.'}
                  </pre>
                ) : (
                  <pre
                    className="whitespace-pre-wrap rounded-xl border p-4 text-xs font-mono leading-relaxed max-h-[60vh] overflow-auto"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                      color: 'var(--text-primary)',
                    }}
                    data-testid="text-preview-pre"
                  >
                    {resolvedText || 'No text content.'}
                  </pre>
                )
              )}

              {tab === 'extracted' && (
                <div className="space-y-4 text-xs">
                  {doc.structured_summary && Object.keys(doc.structured_summary).length > 0 && (
                    <div
                      className="rounded-xl border p-3.5 space-y-1.5"
                      style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                    >
                      <div className="font-semibold">Structured Summary</div>
                      <pre className="whitespace-pre-wrap text-[11px] font-mono">
                        {JSON.stringify(doc.structured_summary, null, 2)}
                      </pre>
                    </div>
                  )}
                  <div className="space-y-2">
                    {doc.chunks.map((c) => (
                      <div
                        key={c.chunk_index}
                        className="rounded-xl border p-3 space-y-1"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      >
                        <div className="text-[11px] font-semibold" style={{ color: 'var(--brand-primary)' }}>
                          {c.section_label}
                        </div>
                        <pre className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed">
                          {c.content}
                        </pre>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {tab === 'notes' && (
                <div className="space-y-2 text-xs">
                  {doc.notes.length === 0 ? (
                    <div style={{ color: 'var(--text-muted)' }}>No notes or directives attached yet.</div>
                  ) : (
                    doc.notes.map((n) => (
                      <div
                        key={n.id}
                        className="rounded-xl border p-3 space-y-1"
                        style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                      >
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                        >
                          {n.directive_tag}
                        </span>
                        <div className="pt-1">{n.note_text}</div>
                      </div>
                    ))
                  )}
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
