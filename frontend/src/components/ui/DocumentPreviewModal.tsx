import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, FileText, Pencil, Search, Sparkles, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  downloadAuthenticatedDocument,
  openOrShareAuthenticatedDocument,
} from '../../lib/document-download';
import {
  DocumentPreviewResponseSchema,
  VaultDocumentDTOSchema,
  type DocumentCategory,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import type { NavRoute } from '../layout/AppShell';
import { Button } from './Button';
import { DatePicker } from './DatePicker';
import { SegmentedControl } from './SegmentedControl';
import { Select } from './Select';
import { TextInput } from './TextInput';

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

function toColLetter(idx: number): string {
  let n = idx + 1;
  let out = '';
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

function parseSortableNumber(raw: string): number | null {
  const cleaned = raw.trim().replace(/[$,%\s]/g, '');
  if (!cleaned || !/^[+-]?\d+(?:\.\d+)?$/.test(cleaned)) return null;
  const n = Number(cleaned);
  return Number.isFinite(n) ? n : null;
}

function ExcelSheetGrid({
  headers,
  bodyRows,
  totalRows,
  colCount,
  filter,
  onFilterChange,
  banners,
  tableTestId,
}: {
  headers: string[];
  bodyRows: string[][];
  totalRows?: number;
  colCount: number;
  filter: string;
  onFilterChange: (v: string) => void;
  banners?: string[] | undefined;
  tableTestId: string;
}) {
  const [sortState, setSortState] = useState<{ col: number; dir: 'asc' | 'desc' } | null>(null);
  const [activeCell, setActiveCell] = useState<{ row: number; col: number; value: string }>(() => ({
    row: 1,
    col: 0,
    value: headers[0] ?? '',
  }));
  const [copied, setCopied] = useState(false);

  const normalizedFilter = filter.trim().toLowerCase();
  const filtered = useMemo(
    () =>
      normalizedFilter
        ? bodyRows.filter((row) => row.some((cell) => cell.toLowerCase().includes(normalizedFilter)))
        : bodyRows,
    [bodyRows, normalizedFilter],
  );

  const sortedRows = useMemo(() => {
    if (!sortState) return filtered;
    const { col, dir } = sortState;
    const mult = dir === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const av = a[col] ?? '';
      const bv = b[col] ?? '';
      const an = parseSortableNumber(av);
      const bn = parseSortableNumber(bv);
      if (an !== null && bn !== null) return (an - bn) * mult;
      return av.localeCompare(bv, undefined, { numeric: true, sensitivity: 'base' }) * mult;
    });
  }, [filtered, sortState]);

  const handleCopyCsv = async () => {
    const csvLines = [headers, ...sortedRows].map((r) =>
      Array.from({ length: colCount }, (_, c) => {
        const val = r[c] ?? '';
        return /[",\n\r]/.test(val) ? `"${val.replace(/"/g, '""')}"` : val;
      }).join(','),
    );
    const csvText = csvLines.join('\n');
    try {
      await navigator.clipboard?.writeText(csvText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="space-y-2.5">
      {banners && banners.length > 0 && (
        <div
          data-testid="excel-modal-banners"
          className="rounded-lg border px-3 py-1.5 text-xs font-medium bg-emerald-50/80 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          {banners.join(' · ')}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span
          className="inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-medium tabular-nums"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            color: 'var(--text-secondary)',
          }}
        >
          {sortedRows.length} {sortedRows.length === 1 ? 'row' : 'rows'}
          {totalRows && totalRows > bodyRows.length + 1
            ? ` (250 of ${totalRows} shown)`
            : normalizedFilter
              ? ` (of ${bodyRows.length})`
              : ''}{' '}
          · {colCount} {colCount === 1 ? 'column' : 'columns'}
        </span>
        <div className="flex items-center gap-2 w-full sm:w-auto">
          <div className="relative flex-1 sm:w-56">
            <Search
              className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
              style={{ color: 'var(--text-muted)' }}
            />
            <input
              type="search"
              value={filter}
              onChange={(e) => onFilterChange(e.target.value)}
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
          <button
            type="button"
            data-testid="copy-csv-btn"
            onClick={() => void handleCopyCsv()}
            className="rounded-lg border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface)',
              color: copied ? '#1D6F42' : 'var(--text-primary)',
            }}
          >
            {copied ? 'Copied!' : 'Copy CSV'}
          </button>
        </div>
      </div>

      <div
        data-testid="excel-formula-bar"
        className="flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        <span
          className="rounded px-1.5 py-0.5 font-mono text-[11px] font-bold"
          style={{ backgroundColor: '#1D6F42', color: '#ffffff' }}
        >
          {toColLetter(activeCell.col)}
          {activeCell.row}
        </span>
        <span className="font-mono text-xs truncate" style={{ color: 'var(--text-primary)' }}>
          {activeCell.value || '—'}
        </span>
      </div>

      <div
        className="max-h-[56vh] overflow-auto rounded-xl border"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface)',
        }}
      >
        <table className="w-full border-separate border-spacing-0 text-xs" data-testid={tableTestId}>
          <thead>
            <tr>
              <th
                className="sticky left-0 top-0 z-30 w-9 h-7 px-2 py-1 text-center font-mono text-[10px] font-semibold border-b border-r border-slate-200 dark:border-slate-700"
                style={{ backgroundColor: 'var(--bg-surface-elevated)', color: 'var(--text-muted)' }}
              >
                #
              </th>
              {Array.from({ length: colCount }, (_, colIdx) => (
                <th
                  key={colIdx}
                  className="sticky top-0 z-20 h-7 px-3 py-1 text-center font-mono text-[10px] font-semibold border-b border-r border-slate-200 dark:border-slate-700"
                  style={{ backgroundColor: 'var(--bg-surface-elevated)', color: 'var(--text-muted)' }}
                >
                  {toColLetter(colIdx)}
                </th>
              ))}
            </tr>
            <tr>
              <th
                className="sticky left-0 top-7 z-30 px-2 py-2 text-center font-mono text-[11px] border-b border-r border-slate-200 dark:border-slate-700"
                style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-muted)' }}
              >
                1
              </th>
              {Array.from({ length: colCount }, (_, colIdx) => {
                const label = headers[colIdx] || `Column ${colIdx + 1}`;
                const isSorted = sortState?.col === colIdx;
                return (
                  <th
                    key={colIdx}
                    className="sticky top-7 z-20 px-3 py-2 text-left font-semibold whitespace-nowrap border-b border-r border-slate-200 dark:border-slate-700"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)', color: '#1D6F42' }}
                  >
                    <button
                      type="button"
                      data-testid={`excel-sort-col-${colIdx}`}
                      onClick={() => {
                        setActiveCell({ row: 1, col: colIdx, value: label });
                        setSortState((prev) =>
                          prev?.col === colIdx
                            ? prev.dir === 'asc'
                              ? { col: colIdx, dir: 'desc' }
                              : null
                            : { col: colIdx, dir: 'asc' },
                        );
                      }}
                      className="inline-flex items-center gap-1 cursor-pointer hover:underline"
                    >
                      <span>{label}</span>
                      {isSorted && <span>{sortState.dir === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {sortedRows.length === 0 ? (
              <tr>
                <td
                  colSpan={Math.max(colCount + 1, 1)}
                  className="px-3 py-6 text-center text-xs"
                  style={{ color: 'var(--text-muted)' }}
                >
                  No rows match “{filter}”.
                </td>
              </tr>
            ) : (
              sortedRows.map((row, rowIdx) => (
                <tr
                  key={rowIdx}
                  style={{
                    backgroundColor: rowIdx % 2 === 1 ? 'var(--bg-surface-subtle)' : 'transparent',
                  }}
                >
                  <td
                    className="sticky left-0 z-10 px-2 py-1.5 text-center font-mono text-[11px] border-b border-r border-slate-200 dark:border-slate-700"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-muted)' }}
                  >
                    {rowIdx + 2}
                  </td>
                  {Array.from({ length: colCount }, (_, colIdx) => {
                    const rawCell = row[colIdx] ?? '';
                    const isEmpty = rawCell.trim() === '';
                    const numeric = isNumericCell(rawCell);
                    const isSelected = activeCell.row === rowIdx + 2 && activeCell.col === colIdx;
                    return (
                      <td
                        key={colIdx}
                        onClick={() =>
                          setActiveCell({ row: rowIdx + 2, col: colIdx, value: rawCell })
                        }
                        className={`px-3 py-1.5 whitespace-nowrap border-b border-r border-slate-200 dark:border-slate-700 cursor-pointer ${
                          numeric ? 'text-right tabular-nums font-mono' : 'text-left'
                        } ${isSelected ? 'ring-2 ring-inset ring-emerald-600' : ''}`}
                        style={{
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
  );
}

export function DocumentPreviewModal({
  documentId,
  initialPage = 1,
  onClose,
  onNavigate,
}: {
  documentId: string | null;
  initialPage?: number | undefined;
  onClose: () => void;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const queryClient = useQueryClient();
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);
  const [tab, setTab] = useState<'rendered' | 'extracted' | 'notes'>('rendered');
  const [csvFilter, setCsvFilter] = useState('');
  const [activeSheetIdx, setActiveSheetIdx] = useState(0);
  const [editMetaOpen, setEditMetaOpen] = useState(false);
  const [metaTitle, setMetaTitle] = useState('');
  const [metaCategory, setMetaCategory] = useState<DocumentCategory>('other');
  const [metaDate, setMetaDate] = useState('');
  const [metaVisibility, setMetaVisibility] = useState<'household' | 'private'>('household');
  const [metaError, setMetaError] = useState<string | null>(null);
  const [pdfPage, setPdfPage] = useState(() => Math.max(1, initialPage));
  const [pdfPageFailed, setPdfPageFailed] = useState(false);
  const [downloadBusy, setDownloadBusy] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  useEffect(() => {
    setActiveSheetIdx(0);
    setCsvFilter('');
    setEditMetaOpen(false);
    setMetaError(null);
    setPdfPage(Math.max(1, initialPage));
    setPdfPageFailed(false);
    setDownloadError(null);
  }, [documentId, initialPage]);

  const query = useQuery({
    queryKey: ['documents', 'preview', documentId],
    queryFn: () =>
      apiRequest(`/api/v1/documents/${documentId}/preview`, {
        schema: DocumentPreviewResponseSchema,
      }),
    enabled: !!documentId,
    placeholderData: () => undefined,
  });

  const doc = documentId ? query.data : undefined;
  useEffect(() => {
    if (!doc) return;
    setMetaTitle(doc.title);
    setMetaCategory(doc.category);
    setMetaDate(doc.document_date ?? '');
    setMetaVisibility(doc.visibility);
  }, [doc]);

  const updateMeta = useMutation({
    mutationFn: (body: {
      title: string;
      category: DocumentCategory;
      document_date: string;
      visibility: 'household' | 'private';
    }) =>
      apiRequest(`/api/v1/documents/${documentId}`, {
        method: 'PATCH',
        body,
        schema: VaultDocumentDTOSchema,
      }),
    onSuccess: () => {
      setMetaError(null);
      setEditMetaOpen(false);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      void queryClient.invalidateQueries({ queryKey: ['documents', 'preview', documentId] });
    },
    onError: (err) => {
      setMetaError(err instanceof ApiError ? err.message : 'Failed to update metadata.');
    },
  });

  const rawExt = (doc?.file_ext ?? '').trim().toLowerCase();
  const ext = rawExt && !rawExt.startsWith('.') ? `.${rawExt}` : rawExt;
  const mime = (doc?.mime_type ?? '').toLowerCase();
  const hasXlsxSheets = Boolean(doc?.sheets && doc.sheets.length > 0);
  const isPdf = ext === '.pdf' || mime === 'application/pdf';
  const isImage =
    ['.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp'].includes(ext) ||
    mime.startsWith('image/');
  const isBinaryOffice =
    !hasXlsxSheets &&
    (['.xlsx', '.xls', '.docx', '.pptx', '.zip', '.heic'].includes(ext) ||
      mime.startsWith('application/vnd.openxmlformats') ||
      mime === 'application/msword' ||
      mime === 'application/vnd.ms-excel' ||
      mime === 'application/zip');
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
    placeholderData: () => undefined,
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
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-2 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Document Preview"
      data-testid="document-preview-modal"
    >
      <div
        className="w-full max-w-4xl max-h-[94dvh] flex flex-col rounded-[14px] border overflow-hidden"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div
          className="px-3.5 sm:px-5 py-3 border-b space-y-2.5"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <FileText className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
              <div className="min-w-0 flex-1">
                <h3 className="text-sm font-semibold truncate">{doc?.title ?? 'Loading document…'}</h3>
                {doc && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                    <span className="truncate">
                      v{doc.version_number} · {doc.document_date} · {doc.filename}
                    </span>
                    {Boolean(doc.structured_summary?.['ocr_applied']) && (
                      <span
                        data-testid="preview-ocr-badge"
                        className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        OCR
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close preview"
              className="p-1.5 rounded-lg cursor-pointer shrink-0"
              style={{ color: 'var(--text-muted)' }}
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <SegmentedControl
              ariaLabel="Document preview tab"
              value={tab}
              onChange={setTab}
              options={[
                { value: 'rendered', label: 'Rendered' },
                { value: 'extracted', label: 'Text' },
                { value: 'notes', label: `Notes (${doc?.notes.length ?? 0})` },
              ]}
            />
            {doc && (
              <button
                type="button"
                data-testid="preview-edit-metadata-btn"
                aria-expanded={editMetaOpen}
                onClick={() => setEditMetaOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{
                  borderColor: editMetaOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
                  backgroundColor: editMetaOpen ? 'var(--brand-subtle)' : 'transparent',
                  color: editMetaOpen ? 'var(--brand-primary)' : 'var(--text-primary)',
                }}
              >
                <Pencil className="h-3.5 w-3.5" />
                <span>Edit</span>
              </button>
            )}
            {doc && onNavigate && (
              <button
                type="button"
                data-testid="preview-ask-advisor-btn"
                onClick={() => {
                  setPendingAdvisorPrompt(
                    `Analyze my vault document "${doc.title}" (${doc.document_date ?? ''}) and summarize key takeaways and action items.`,
                  );
                  onClose();
                  onNavigate('advisor');
                }}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{
                  borderColor: 'var(--brand-primary)',
                  backgroundColor: 'var(--brand-subtle)',
                  color: 'var(--brand-primary)',
                }}
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>Ask Advisor</span>
              </button>
            )}
            {doc?.has_raw_file && (
              <a
                href={contentUrl}
                download={doc.filename}
                data-testid="preview-download-btn"
                onClick={(e) => {
                  e.preventDefault();
                  if (!documentId || downloadBusy) return;
                  setDownloadBusy(true);
                  setDownloadError(null);
                  void downloadAuthenticatedDocument(documentId, doc.filename)
                    .catch((err) => {
                      setDownloadError(err instanceof Error ? err.message : 'Download failed.');
                    })
                    .finally(() => setDownloadBusy(false));
                }}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                <Download className="h-3.5 w-3.5" />
                <span>{downloadBusy ? 'Downloading…' : 'Download'}</span>
              </a>
            )}
          </div>
        </div>

        {doc && editMetaOpen && (
          <form
            data-testid="preview-metadata-editor"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              if (!metaTitle.trim()) return;
              updateMeta.mutate({
                title: metaTitle.trim(),
                category: metaCategory,
                document_date: metaDate,
                visibility: metaVisibility,
              });
            }}
            className="px-5 py-3 border-b space-y-3"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            {metaError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-1.5 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {metaError}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <TextInput
                compact
                label="Title"
                value={metaTitle}
                onChange={(e) => setMetaTitle(e.target.value)}
                required
              />
              <Select
                compact
                label="Category"
                value={metaCategory}
                onChange={(e) => setMetaCategory(e.target.value as DocumentCategory)}
              >
                <option value="paystubs_w2">Paystubs &amp; W-2s</option>
                <option value="tax_returns">Tax Returns</option>
                <option value="bank_credit_statements">Bank &amp; Card</option>
                <option value="portfolio_statements">Portfolio</option>
                <option value="insurance_benefits">Insurance &amp; Benefits</option>
                <option value="other">Other</option>
              </Select>
              <div>
                <label className="block text-xs font-medium mb-1">Document Date</label>
                <DatePicker
                  value={metaDate}
                  onChange={setMetaDate}
                  ariaLabel="Edit document date"
                  className="w-full"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Visibility</label>
                <SegmentedControl
                  ariaLabel="Edit document visibility"
                  value={metaVisibility}
                  onChange={setMetaVisibility}
                  options={[
                    { value: 'household', label: 'Household' },
                    { value: 'private', label: 'Private' },
                  ]}
                />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setEditMetaOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                size="sm"
                loading={updateMeta.isPending}
                data-testid="save-metadata-btn"
              >
                Save Metadata
              </Button>
            </div>
          </form>
        )}

        <div className="flex-1 overflow-y-auto p-3.5 sm:p-5">
          {downloadError && (
            <div
              role="alert"
              data-testid="preview-download-error"
              className="mb-3 rounded-lg px-3 py-2 text-xs font-medium"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              {downloadError}
            </div>
          )}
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
                hasXlsxSheets && doc.sheets ? (
                  (() => {
                    const sheet = doc.sheets[activeSheetIdx] ?? doc.sheets[0]!;
                    const headers = sheet.rows[0] ?? [];
                    const bodyRows = sheet.rows.slice(1);
                    const colCount = Math.max(sheet.col_count, headers.length, 0);
                    const filtered = normalizedFilter
                      ? bodyRows.filter((row) =>
                          row.some((cell) => cell.toLowerCase().includes(normalizedFilter)),
                        )
                      : bodyRows;

                    return (
                      <div className="space-y-3">
                        {doc.sheets.length > 1 && (
                          <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar pb-1">
                            {doc.sheets.map((s, idx) => (
                              <button
                                key={s.name}
                                type="button"
                                data-testid={`xlsx-sheet-tab-${idx}`}
                                onClick={() => setActiveSheetIdx(idx)}
                                className="rounded-lg border px-3 py-1 text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer"
                                style={{
                                  borderColor:
                                    idx === activeSheetIdx
                                      ? 'var(--brand-primary)'
                                      : 'var(--border-subtle)',
                                  backgroundColor:
                                    idx === activeSheetIdx
                                      ? 'var(--brand-subtle)'
                                      : 'var(--bg-surface-subtle)',
                                  color:
                                    idx === activeSheetIdx
                                      ? 'var(--brand-primary)'
                                      : 'var(--text-secondary)',
                                }}
                              >
                                {s.name}
                              </button>
                            ))}
                          </div>
                        )}

                        <ExcelSheetGrid
                          headers={headers}
                          bodyRows={bodyRows}
                          totalRows={sheet.total_rows}
                          colCount={colCount}
                          filter={csvFilter}
                          onFilterChange={setCsvFilter}
                          banners={sheet.banners}
                          tableTestId="xlsx-preview-table"
                        />
                      </div>
                    );
                  })()
                ) : isPdf ? (
                  doc.has_raw_file && !pdfPageFailed ? (
                    <div className="space-y-3">
                      <div
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
                        style={{
                          borderColor: 'var(--border-subtle)',
                          backgroundColor: 'var(--bg-surface-subtle)',
                        }}
                      >
                        {(doc.page_count ?? 1) > 1 ? (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              data-testid="pdf-prev-page-btn"
                              disabled={pdfPage <= 1}
                              onClick={() => setPdfPage((p) => Math.max(1, p - 1))}
                              className="rounded border px-2 py-1 text-xs font-medium cursor-pointer disabled:opacity-45"
                              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                            >
                              Prev
                            </button>
                            <span className="tabular-nums font-medium" data-testid="pdf-page-indicator">
                              Page {pdfPage} of {doc.page_count}
                            </span>
                            <select
                              aria-label="Jump to page"
                              value={pdfPage}
                              onChange={(e) => setPdfPage(Number(e.target.value))}
                              className="rounded border px-1.5 py-1 text-xs"
                              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                            >
                              {Array.from({ length: doc.page_count ?? 1 }, (_, i) => i + 1).map((p) => (
                                <option key={p} value={p}>
                                  p.{p}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              data-testid="pdf-next-page-btn"
                              disabled={pdfPage >= (doc.page_count ?? 1)}
                              onClick={() => setPdfPage((p) => Math.min(doc.page_count ?? 1, p + 1))}
                              className="rounded border px-2 py-1 text-xs font-medium cursor-pointer disabled:opacity-45"
                              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                            >
                              Next
                            </button>
                          </div>
                        ) : (
                          <span className="text-xs font-medium" style={{ color: 'var(--text-secondary)' }}>
                            Page 1
                          </span>
                        )}
                        <a
                          href={contentUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          data-testid="preview-open-pdf-btn"
                          onClick={(e) => {
                            e.preventDefault();
                            if (!documentId || downloadBusy) return;
                            setDownloadBusy(true);
                            setDownloadError(null);
                            void openOrShareAuthenticatedDocument(documentId, doc.filename, doc.title)
                              .catch((err) => {
                                setDownloadError(err instanceof Error ? err.message : 'Unable to open PDF.');
                              })
                              .finally(() => setDownloadBusy(false));
                          }}
                          className="text-xs font-semibold hover:underline cursor-pointer"
                          style={{ color: 'var(--brand-primary)' }}
                        >
                          Open PDF
                        </a>
                      </div>
                      <img
                        src={`/api/v1/documents/${documentId}/pages/${pdfPage}`}
                        alt={`${doc.title} — Page ${pdfPage}`}
                        data-testid="pdf-page-preview-img"
                        onError={() => setPdfPageFailed(true)}
                        className="w-full h-auto rounded-lg border bg-white"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      />
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div
                        className="rounded-lg px-3 py-2 text-xs"
                        style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                      >
                        {pdfPageFailed
                          ? 'Rendered page image unavailable — showing extracted text below.'
                          : 'Original binary file was not stored for this legacy upload — showing encrypted extracted text below.'}
                      </div>
                      <pre
                        data-testid="pdf-fallback-pre"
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
                    <ExcelSheetGrid
                      headers={csvHeaders}
                      bodyRows={csvBodyRows}
                      colCount={csvColCount}
                      filter={csvFilter}
                      onFilterChange={setCsvFilter}
                      tableTestId="csv-preview-table"
                    />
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
