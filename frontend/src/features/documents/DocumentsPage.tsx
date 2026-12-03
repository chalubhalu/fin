import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { DatePicker } from '../../components/ui/DatePicker';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ChevronDown,
  Eye,
  FileText,
  History,
  Lock,
  MessageSquarePlus,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  BatchDocumentUploadResponseSchema,
  CreateAndLinkAccountResponseSchema,
  DocumentsListResponseSchema,
  ReanalyzeDocumentsResponseSchema,
  TaxFiledReturnSchema,
  VaultDocumentDTOSchema,
  type BatchDocumentUploadResponse,
  type DirectiveTag,
  type DocumentCategory,
  type ReanalyzeDocumentsResponse,
  type TaxFiledReturn,
  type VaultDocumentDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { Button } from '../../components/ui/Button';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { TextInput } from '../../components/ui/TextInput';
import { VaultAskBar } from '../../components/ui/VaultAskBar';
import {
  TaxPacketInsightsList,
  TaxSubDocumentsList,
} from '../../components/widgets/TaxPacketViewer';
import { PendingActionsCard } from '../../components/widgets/PendingActionsCard';

const CATEGORIES: { value: 'all' | DocumentCategory; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'paystubs_w2', label: 'Paystubs & W-2s' },
  { value: 'tax_returns', label: 'Tax Returns' },
  { value: 'bank_credit_statements', label: 'Bank & Card' },
  { value: 'portfolio_statements', label: 'Portfolio' },
  { value: 'insurance_benefits', label: 'Insurance & Benefits' },
  { value: 'other', label: 'Other' },
];

const DIRECTIVE_LABELS: Record<DirectiveTag, string> = {
  general: 'General Note',
  tax_hint: 'Tax Hint',
  cashflow_hint: 'Cashflow Hint',
  forecast_hint: 'Forecast Hint',
  ignore_item: 'Ignore Item',
};

function parseDocumentTaxPacket(doc: VaultDocumentDTO): TaxFiledReturn | null {
  if (doc.category !== 'tax_returns') return null;
  const rawPacket = doc.structured_summary?.['tax_packet'];
  if (!rawPacket || typeof rawPacket !== 'object') return null;
  const rawTaxYear = doc.structured_summary?.['tax_year'];
  const parsed = TaxFiledReturnSchema.safeParse({
    document_id: doc.id,
    document_title: doc.title,
    tax_year: typeof rawTaxYear === 'number' ? rawTaxYear : undefined,
    ...(rawPacket as Record<string, unknown>),
  });
  return parsed.success ? parsed.data : null;
}

export function DocumentsPage({ currentUserId }: { currentUserId: string }) {
  const scope = useUiStore((s) => s.scope);
  const focusDocumentId = useUiStore((s) => s.focusDocumentId);
  const setFocusDocumentId = useUiStore((s) => s.setFocusDocumentId);
  const queryClient = useQueryClient();

  const [categoryFilter, setCategoryFilter] = useState<'all' | DocumentCategory>('all');
  const [searchQ, setSearchQ] = useState('');
  const [expandedSeries, setExpandedSeries] = useState<Record<string, boolean>>({});
  const [highlightedDocId, setHighlightedDocId] = useState<string | null>(null);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [renamingDocId, setRenamingDocId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');

  useEffect(() => {
    if (!focusDocumentId) return;
    setHighlightedDocId(focusDocumentId);
    setPreviewDocId(focusDocumentId);
    setFocusDocumentId(null);
  }, [focusDocumentId, setFocusDocumentId]);

  // Upload state (supports batch up to 20 files)
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [uploadTitle, setUploadTitle] = useState('');
  const [uploadCategory, setUploadCategory] = useState<'auto' | DocumentCategory>('auto');
  const [uploadDate, setUploadDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [uploadSeriesKey, setUploadSeriesKey] = useState('');
  const [uploadVisibility, setUploadVisibility] = useState<'household' | 'private'>('household');
  const [uploadNote, setUploadNote] = useState('');
  const [uploadTag, setUploadTag] = useState<DirectiveTag>('general');
  const [batchResult, setBatchResult] = useState<BatchDocumentUploadResponse | null>(null);
  const [reanalyzeResult, setReanalyzeResult] = useState<ReanalyzeDocumentsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Inline add note & account linking state per document
  const [noteDrafts, setNoteDrafts] = useState<Record<string, { text: string; tag: DirectiveTag }>>({});
  const [linkAccountByDoc, setLinkAccountByDoc] = useState<Record<string, string>>({});
  const [editingLinkByDoc, setEditingLinkByDoc] = useState<Record<string, boolean>>({});
  const [expandedTaxPackets, setExpandedTaxPackets] = useState<Record<string, boolean>>({});

  const accountsQuery = useQuery({
    queryKey: ['accounts', 'household'],
    queryFn: () =>
      apiRequest('/api/v1/accounts?scope=household', { schema: AccountsListResponseSchema }),
  });

  const docsQuery = useQuery({
    queryKey: ['documents', scope, categoryFilter, searchQ],
    queryFn: () => {
      const params = new URLSearchParams({ scope });
      if (categoryFilter !== 'all') params.set('category', categoryFilter);
      if (searchQ.trim()) params.set('q', searchQ.trim());
      return apiRequest(`/api/v1/documents?${params.toString()}`, {
        schema: DocumentsListResponseSchema,
      });
    },
  });

  const invalidateDocs = () => {
    void queryClient.invalidateQueries({ queryKey: ['documents'] });
    void queryClient.invalidateQueries({ queryKey: ['advisor'] });
    void queryClient.invalidateQueries({ queryKey: ['tax'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
    void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    void queryClient.invalidateQueries({ queryKey: ['holdings'] });
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['forecast'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['pending-actions'] });
  };

  const uploadDoc = useMutation({
    mutationFn: async () => {
      if (uploadFiles.length === 0) throw new Error('Select at least one file.');

      // Single file with explicit category & custom title/series uses single upload endpoint
      if (
        uploadFiles.length === 1 &&
        uploadCategory !== 'auto' &&
        (uploadTitle.trim() || uploadSeriesKey.trim())
      ) {
        const fd = new FormData();
        fd.append('file', uploadFiles[0]!);
        fd.append('category', uploadCategory);
        fd.append('document_date', uploadDate);
        fd.append('visibility', uploadVisibility);
        if (uploadTitle.trim()) fd.append('title', uploadTitle.trim());
        if (uploadSeriesKey.trim()) fd.append('series_key', uploadSeriesKey.trim());

        const created = await apiRequest('/api/v1/documents/upload', {
          method: 'POST',
          formData: fd,
          schema: VaultDocumentDTOSchema,
        });

        if (uploadNote.trim() && !created.duplicate && !created.skipped) {
          await apiRequest(`/api/v1/documents/${created.id}/notes`, {
            method: 'POST',
            body: { note_text: uploadNote.trim(), directive_tag: uploadTag },
          });
        }
        return { kind: 'single' as const, doc: created };
      }

      const fd = new FormData();
      for (const f of uploadFiles) {
        fd.append('files', f);
      }
      fd.append('category', uploadCategory);
      fd.append('visibility', uploadVisibility);
      fd.append('document_date', uploadDate);
      if (uploadNote.trim()) {
        fd.append('note_text', uploadNote.trim());
        fd.append('directive_tag', uploadTag);
      }

      const batch = await apiRequest('/api/v1/documents/upload-batch', {
        method: 'POST',
        formData: fd,
        schema: BatchDocumentUploadResponseSchema,
      });
      return { kind: 'batch' as const, batch };
    },
    onSuccess: (res) => {
      setError(null);
      if (res.kind === 'single') {
        setBatchResult(null);
        if (res.doc.duplicate || res.doc.skipped) {
          setStatusMsg(
            `Skipped duplicate "${res.doc.filename}" (${res.doc.duplicate_reason ?? 'duplicate'}).`,
          );
        } else {
          setStatusMsg(`Uploaded "${res.doc.title}" (v${res.doc.version_number}) into encrypted vault.`);
        }
      } else {
        setBatchResult(res.batch);
        const skipped =
          res.batch.skipped_duplicates ??
          res.batch.results.filter((r) => r.status === 'duplicate').length;
        setStatusMsg(
          `Uploaded ${res.batch.succeeded} of ${res.batch.total}${
            skipped > 0 ? ` · Skipped ${skipped} duplicate(s)` : ''
          }${res.batch.failed > 0 ? ` · ${res.batch.failed} failed` : ''}.`,
        );
      }
      setUploadFiles([]);
      setUploadTitle('');
      setUploadSeriesKey('');
      setUploadNote('');
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Upload failed.'),
  });

  const addNote = useMutation({
    mutationFn: ({ docId, text, tag }: { docId: string; text: string; tag: DirectiveTag }) =>
      apiRequest(`/api/v1/documents/${docId}/notes`, {
        method: 'POST',
        body: { note_text: text, directive_tag: tag },
      }),
    onSuccess: (_res, vars) => {
      setNoteDrafts((prev) => ({ ...prev, [vars.docId]: { text: '', tag: 'general' } }));
      invalidateDocs();
    },
  });

  const deleteNote = useMutation({
    mutationFn: ({ docId, noteId }: { docId: string; noteId: string }) =>
      apiRequest(`/api/v1/documents/${docId}/notes/${noteId}`, { method: 'DELETE' }),
    onSuccess: () => invalidateDocs(),
  });

  const renameDoc = useMutation({
    mutationFn: ({ docId, title }: { docId: string; title: string }) =>
      apiRequest(`/api/v1/documents/${docId}`, {
        method: 'PATCH',
        body: { title },
        schema: VaultDocumentDTOSchema,
      }),
    onSuccess: (updated) => {
      setRenamingDocId(null);
      setRenameDraft('');
      setStatusMsg(`Renamed document to "${updated.title}".`);
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Rename failed.'),
  });

  const deleteDoc = useMutation({
    mutationFn: (docId: string) => apiRequest(`/api/v1/documents/${docId}`, { method: 'DELETE' }),
    onSuccess: () => invalidateDocs(),
  });

  const reanalyzeAll = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/documents/reanalyze?scope=${scope}`, {
        method: 'POST',
        schema: ReanalyzeDocumentsResponseSchema,
      }),
    onSuccess: (res) => {
      setError(null);
      setReanalyzeResult(res);
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Re-analysis failed.'),
  });

  const reanalyzeOne = useMutation({
    mutationFn: (docId: string) =>
      apiRequest(`/api/v1/documents/${docId}/reanalyze`, {
        method: 'POST',
        schema: ReanalyzeDocumentsResponseSchema,
      }),
    onSuccess: (res) => {
      setError(null);
      setReanalyzeResult(res);
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Re-analysis failed.'),
  });

  const linkAccountMutation = useMutation({
    mutationFn: ({ docId, accountId }: { docId: string; accountId: string }) =>
      apiRequest(`/api/v1/documents/${docId}/link-account`, {
        method: 'POST',
        body: { account_id: accountId },
        schema: ReanalyzeDocumentsResponseSchema,
      }),
    onSuccess: (res, vars) => {
      setError(null);
      setReanalyzeResult(res);
      setStatusMsg('Linked document to account and synced.');
      setEditingLinkByDoc((p) => ({ ...p, [vars.docId]: false }));
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to link account.'),
  });

  const createAndLinkMutation = useMutation({
    mutationFn: (docId: string) =>
      apiRequest(`/api/v1/documents/${docId}/create-and-link-account`, {
        method: 'POST',
        body: {},
        schema: CreateAndLinkAccountResponseSchema,
      }),
    onSuccess: (res, docId) => {
      setError(null);
      setReanalyzeResult(res.reanalyze);
      const syncedCount = res.reanalyze.updated || res.reanalyze.scanned || 1;
      setStatusMsg(
        `Created "${res.account.name}" and synced ${syncedCount} document${syncedCount === 1 ? '' : 's'}.`,
      );
      setEditingLinkByDoc((p) => ({ ...p, [docId]: false }));
      invalidateDocs();
      void queryClient.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : 'Failed to create and link account.'),
  });

  const householdAccounts = accountsQuery.data?.accounts ?? [];

  const allDocs = docsQuery.data?.documents ?? [];
  const unroutedDocs = useMemo(
    () =>
      allDocs.filter(
        (d) =>
          ['paystubs_w2', 'portfolio_statements', 'bank_credit_statements', 'tax_returns'].includes(
            d.category,
          ) &&
          (d.routed_targets.length === 0 ||
            (d.routed_targets.length === 1 && d.routed_targets[0] === 'rag')),
      ),
    [allDocs],
  );

  // Group by series_key, sorting each series descending by version_number
  const groupedSeries = useMemo(() => {
    const map = new Map<string, VaultDocumentDTO[]>();
    for (const d of allDocs) {
      const list = map.get(d.series_key) ?? [];
      list.push(d);
      map.set(d.series_key, list);
    }
    return [...map.entries()].map(([seriesKey, versions]) => {
      const sorted = [...versions].sort((a, b) => b.version_number - a.version_number);
      return { seriesKey, latest: sorted[0]!, versions: sorted };
    });
  }, [allDocs]);

  const handleUploadSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    uploadDoc.mutate();
  };

  return (
    <div className="space-y-5">
      {/* Ask Your Financial Vault (Local BM25 RAG) */}
      <VaultAskBar
        scope={scope}
        category={categoryFilter === 'all' ? null : categoryFilter}
        onSelectDocument={(docId) => setHighlightedDocId(docId)}
      />

      {/* Document Clarifications */}
      <PendingActionsCard scope={scope} filterKind="clarification" />

      {/* Unrouted Documents Callout Banner */}
      {unroutedDocs.length > 0 && (
        <div
          data-testid="unrouted-docs-banner"
          className="rounded-xl border px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs"
          style={{
            backgroundColor: 'var(--status-stale-bg)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--status-stale)',
          }}
        >
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 shrink-0" />
            <span>
              <strong>{unroutedDocs.length} existing document(s)</strong> haven&apos;t been routed to
              Tax, Cashflow, or Portfolio yet.
            </span>
          </div>
          <Button
            type="button"
            variant="primary"
            size="sm"
            loading={reanalyzeAll.isPending}
            onClick={() => reanalyzeAll.mutate()}
            data-testid="analyze-incorporate-btn"
          >
            Analyze &amp; Incorporate Now
          </Button>
        </div>
      )}

      {reanalyzeResult && (
        <div
          data-testid="reanalyze-summary-banner"
          className="rounded-xl border px-4 py-3 text-xs flex flex-wrap items-center justify-between gap-2"
          style={{
            backgroundColor: 'var(--status-fresh-bg)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--status-fresh)',
          }}
        >
          <span>
            <strong>
              Re-analyzed {reanalyzeResult.scanned} document(s) ({reanalyzeResult.updated} updated):
            </strong>{' '}
            Tax ({reanalyzeResult.routed_counts.tax}) · Cashflow ({reanalyzeResult.routed_counts.cashflow}) ·
            Portfolio ({reanalyzeResult.routed_counts.portfolio}) · Transactions (
            {reanalyzeResult.routed_counts.transactions}) · Forecast ({reanalyzeResult.routed_counts.forecast})
          </span>
        </div>
      )}

      {/* Drag & Drop Document Upload */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div>
          <h2 className="text-sm font-semibold">Upload to Encrypted Document Vault</h2>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Versioned by series key, encrypted inside SQLCipher, and indexed for local RAG search
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {error}
          </div>
        )}
        {statusMsg && (
          <div
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            {statusMsg}
          </div>
        )}

        <form onSubmit={handleUploadSubmit} className="space-y-3">
          <FileDropzone
            multiple
            maxFiles={20}
            accept=".pdf,.txt,.md,.csv,.xlsx,.ofx,.qfx"
            selectedFile={null}
            selectedFiles={uploadFiles}
            disabled={uploadDoc.isPending}
            testId="vault-doc-dropzone"
            label="Drag & drop up to 20 PDF, CSV, XLSX, OFX, TXT, or MD documents, or click to browse"
            hint="Max 10 MB per file · Auto-classified & stored encrypted in SQLCipher"
            onFileSelect={() => {}}
            onFilesSelect={setUploadFiles}
          />

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <TextInput
              label="Title (single file optional)"
              placeholder="e.g. Google Paystub Oct 2026"
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
            />
            <Select
              label="Category"
              value={uploadCategory}
              onChange={(e) => setUploadCategory(e.target.value as 'auto' | DocumentCategory)}
            >
              <option value="auto">Auto-detect per file</option>
              {CATEGORIES.filter((c) => c.value !== 'all').map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </Select>
            <div>
              <label className="block text-xs font-medium mb-1">Document Date</label>
              <DatePicker
                value={uploadDate}
                onChange={setUploadDate}
                ariaLabel="Document Date"
                allowClear
                className="w-full"
              />
            </div>
            <TextInput
              label="Version Series Key (optional)"
              placeholder="e.g. 2026-google-paystub"
              value={uploadSeriesKey}
              onChange={(e) => setUploadSeriesKey(e.target.value)}
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-end">
            <div className="sm:col-span-6">
              <TextInput
                label="Initial Note / Agent Directive (optional)"
                placeholder="e.g. Includes annual GSU vest — treat as non-recurring"
                value={uploadNote}
                onChange={(e) => setUploadNote(e.target.value)}
              />
            </div>
            <div className="sm:col-span-3">
              <Select
                label="Directive Tag"
                value={uploadTag}
                onChange={(e) => setUploadTag(e.target.value as DirectiveTag)}
              >
                {Object.entries(DIRECTIVE_LABELS).map(([k, lbl]) => (
                  <option key={k} value={k}>
                    {lbl}
                  </option>
                ))}
              </Select>
            </div>
            <div className="sm:col-span-3 flex items-center justify-between gap-2">
              <SegmentedControl
                ariaLabel="Document visibility"
                value={uploadVisibility}
                onChange={setUploadVisibility}
                options={[
                  { value: 'household', label: 'Household' },
                  { value: 'private', label: 'Private' },
                ]}
              />
              <Button
                type="submit"
                variant="primary"
                disabled={uploadFiles.length === 0}
                loading={uploadDoc.isPending}
                data-testid="vault-upload-btn"
              >
                {uploadFiles.length > 0
                  ? `Upload ${uploadFiles.length} Document${uploadFiles.length === 1 ? '' : 's'}`
                  : 'Upload'}
              </Button>
            </div>
          </div>
        </form>

        {batchResult && (() => {
          const skippedCount =
            batchResult.skipped_duplicates ??
            batchResult.results.filter((r) => r.status === 'duplicate').length;
          return (
            <div
              data-testid="batch-upload-results"
              className="rounded-xl border p-3 space-y-1.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="font-semibold">
                Batch Results ({batchResult.succeeded}/{batchResult.total} uploaded
                {skippedCount > 0 ? ` · ${skippedCount} duplicate(s) skipped` : ''})
              </div>
              <div className="space-y-1">
                {batchResult.results.map((r, i) => (
                  <div key={i} className="flex items-center justify-between gap-2">
                    <span className="truncate font-medium">
                      {r.status === 'uploaded' ? '✓' : r.status === 'duplicate' ? '⊘' : '✗'}{' '}
                      {r.filename}
                    </span>
                    {r.status === 'duplicate' ? (
                      <span
                        className="rounded px-1.5 py-0.5 text-[11px] font-medium whitespace-nowrap"
                        style={{
                          backgroundColor: 'var(--bg-surface)',
                          color: 'var(--text-muted)',
                          border: '1px solid var(--border-subtle)',
                        }}
                      >
                        Duplicate ({r.duplicate_reason ?? 'checksum'})
                      </span>
                    ) : (
                      <span
                        style={{
                          color:
                            r.status === 'uploaded' ? 'var(--fin-gain)' : 'var(--status-error)',
                        }}
                      >
                        {r.status === 'uploaded'
                          ? `${
                              CATEGORIES.find((c) => c.value === r.detected_category)?.label ??
                              r.detected_category
                            }${
                              r.document?.routed_targets?.length
                                ? ` · Auto-fed → ${r.document.routed_targets.join(', ')}`
                                : ''
                            }`
                          : r.error ?? 'Failed'}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          );
        })()}
      </section>

      {/* Category Filter Tabs + Substring Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 text-xs">
          {CATEGORIES.map((c) => (
            <button
              key={c.value}
              type="button"
              onClick={() => setCategoryFilter(c.value)}
              className="rounded-full px-3 py-1 font-medium cursor-pointer"
              style={
                categoryFilter === c.value
                  ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                  : { backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }
              }
            >
              {c.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={reanalyzeAll.isPending}
            onClick={() => reanalyzeAll.mutate()}
            data-testid="reanalyze-all-btn"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${reanalyzeAll.isPending ? 'animate-spin' : ''}`} />
            <span>Re-analyze &amp; Sync All Documents</span>
          </Button>
          <div className="relative w-full sm:w-56">
            <Search
              className="h-3.5 w-3.5 absolute left-3 top-1/2 -translate-y-1/2"
              style={{ color: 'var(--text-muted)' }}
            />
            <input
              type="text"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="Filter documents or notes..."
              className="w-full rounded-lg border pl-8 pr-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
            />
          </div>
        </div>
      </div>

      {/* Grouped Document Series Cards */}
      <div className="space-y-3">
        {groupedSeries.map(({ seriesKey, latest, versions }) => {
          const isExpanded = !!expandedSeries[seriesKey];
          const draft = noteDrafts[latest.id] ?? { text: '', tag: 'general' as DirectiveTag };
          const isHighlighted = versions.some((v) => v.id === highlightedDocId);

          return (
            <article
              key={seriesKey}
              data-testid={`doc-series-${seriesKey}`}
              className="rounded-[14px] border p-4 space-y-3"
              style={{
                backgroundColor: 'var(--bg-surface)',
                borderColor: isHighlighted ? 'var(--brand-primary)' : 'var(--border-subtle)',
                boxShadow: 'var(--shadow-card)',
              }}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <FileText className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                    {renamingDocId === latest.id ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          if (renameDraft.trim()) {
                            renameDoc.mutate({ docId: latest.id, title: renameDraft.trim() });
                          }
                        }}
                        className="inline-flex items-center gap-1.5"
                      >
                        <input
                          type="text"
                          autoFocus
                          aria-label={`Rename ${latest.title}`}
                          value={renameDraft}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Escape') {
                              setRenamingDocId(null);
                              setRenameDraft('');
                            }
                          }}
                          className="rounded-lg border px-2 py-0.5 text-xs font-semibold"
                          style={{ borderColor: 'var(--border-strong)' }}
                        />
                        <button
                          type="submit"
                          disabled={renameDoc.isPending || !renameDraft.trim()}
                          className="rounded px-2 py-0.5 text-[11px] font-semibold text-white cursor-pointer"
                          style={{ backgroundColor: 'var(--brand-primary)' }}
                        >
                          Save
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setRenamingDocId(null);
                            setRenameDraft('');
                          }}
                          className="rounded border px-2 py-0.5 text-[11px] cursor-pointer"
                          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
                        >
                          Cancel
                        </button>
                      </form>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => setPreviewDocId(latest.id)}
                          className="text-sm font-semibold truncate text-left hover:underline cursor-pointer"
                        >
                          {latest.title}
                        </button>
                        {latest.owner_user_id === currentUserId && (
                          <button
                            type="button"
                            data-testid={`rename-doc-${latest.id}`}
                            aria-label={`Edit title for ${latest.title}`}
                            onClick={() => {
                              setRenamingDocId(latest.id);
                              setRenameDraft(latest.title);
                            }}
                            className="p-1 rounded hover:bg-black/5 cursor-pointer"
                            style={{ color: 'var(--text-muted)' }}
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                        )}
                      </>
                    )}
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                      style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                    >
                      v{latest.version_number}
                    </span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                      style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                    >
                      {CATEGORIES.find((c) => c.value === latest.category)?.label ?? latest.category}
                    </span>
                    {latest.visibility === 'private' && (
                      <span
                        className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium"
                        style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
                      >
                        <Lock className="h-2.5 w-2.5" />
                        Private
                      </span>
                    )}
                  </div>
                  <div className="text-xs flex flex-wrap gap-2" style={{ color: 'var(--text-muted)' }}>
                    <span>{latest.document_date}</span>
                    <span className="break-all">· {latest.filename}</span>
                    {latest.owner_display_name && <span>· {latest.owner_display_name}</span>}
                    <span>· {latest.raw_text_char_count.toLocaleString()} chars indexed</span>
                  </div>
                  {(latest.routed_targets?.length ?? 0) > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <span
                        data-testid={`doc-autofed-${latest.id}`}
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
                      >
                        Auto-fed → {latest.routed_targets.join(' · ')}
                      </span>
                      {(() => {
                        const pkt = parseDocumentTaxPacket(latest);
                        if (!pkt?.tax_year) return null;
                        return (
                          <span
                            data-testid={`tax-linked-badge-${latest.id}`}
                            className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                            style={{
                              backgroundColor: 'var(--brand-subtle)',
                              color: 'var(--brand-primary)',
                            }}
                          >
                            Linked to Tax {pkt.tax_year}
                          </span>
                        );
                      })()}
                    </div>
                  )}
                  {(latest.pending_clarifications?.length ?? 0) > 0 && (
                    <div
                      className="rounded-lg px-2.5 py-1.5 text-[11px] font-medium mt-1"
                      style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
                    >
                      Clarification needed: {latest.pending_clarifications.join(' ')}
                    </div>
                  )}
                  {(() => {
                    const rawLinkedId =
                      latest.structured_summary?.['linked_account_id'] ??
                      latest.structured_summary?.['account_id'];
                    const linkedAccountId = typeof rawLinkedId === 'string' ? rawLinkedId : null;
                    const linkedAccount = linkedAccountId
                      ? householdAccounts.find((a) => a.id === linkedAccountId) ?? null
                      : null;
                    const isEditingLink = !!editingLinkByDoc[latest.id];

                    if (linkedAccount && !isEditingLink) {
                      const ingestedTxns = latest.structured_summary?.['ingested_txns'];
                      const holdingsCount = latest.structured_summary?.['holdings_count'];
                      return (
                        <div
                          data-testid={`linked-account-${latest.id}`}
                          className="mt-1.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface-subtle)',
                          }}
                        >
                          <div className="flex flex-wrap items-center gap-2 min-w-0">
                            <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                              {linkedAccount.name}
                              {linkedAccount.mask_last4 ? ` ••${linkedAccount.mask_last4}` : ''}
                            </span>
                            <span
                              className="rounded-full px-2 py-0.5 text-[10px] font-medium capitalize"
                              style={{
                                backgroundColor: 'var(--bg-surface)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              {linkedAccount.account_class}
                            </span>
                            <span className="tabular-nums font-medium" style={{ color: 'var(--text-secondary)' }}>
                              <SensitiveValue
                                kind="money"
                                amountMinor={linkedAccount.current_balance_minor}
                                showCents={false}
                              />
                            </span>
                            {typeof ingestedTxns === 'number' && (
                              <span className="tabular-nums" style={{ color: 'var(--text-muted)' }}>
                                · {ingestedTxns} txns synced
                              </span>
                            )}
                            {typeof holdingsCount === 'number' && holdingsCount > 0 && (
                              <span className="tabular-nums" style={{ color: 'var(--text-muted)' }}>
                                · {holdingsCount} holdings synced
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() =>
                              setEditingLinkByDoc((p) => ({ ...p, [latest.id]: true }))
                            }
                            className="text-[11px] font-medium underline cursor-pointer shrink-0"
                            style={{ color: 'var(--text-secondary)' }}
                          >
                            Change
                          </button>
                        </div>
                      );
                    }

                    const showLinkControls =
                      isEditingLink ||
                      (latest.pending_clarifications?.length ?? 0) > 0 ||
                      latest.category === 'bank_credit_statements' ||
                      latest.category === 'portfolio_statements';

                    if (!showLinkControls) return null;

                    const suggestedAcct = latest.structured_summary?.['suggested_account'];
                    const suggestedName =
                      suggestedAcct &&
                      typeof suggestedAcct === 'object' &&
                      'name' in suggestedAcct &&
                      typeof (suggestedAcct as Record<string, unknown>)['name'] === 'string'
                        ? ((suggestedAcct as Record<string, unknown>)['name'] as string)
                        : null;
                    return (
                      <div
                        className="mt-2 rounded-xl border p-3 space-y-2.5"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          borderColor: 'var(--border-subtle)',
                        }}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className="text-[11px] font-semibold uppercase tracking-wider"
                            style={{ color: 'var(--text-secondary)' }}
                          >
                            {isEditingLink ? 'Change linked account' : 'Account not linked yet'}
                          </span>
                          {isEditingLink && (
                            <button
                              type="button"
                              onClick={() =>
                                setEditingLinkByDoc((p) => ({ ...p, [latest.id]: false }))
                              }
                              className="text-xs font-medium cursor-pointer"
                              style={{ color: 'var(--text-muted)' }}
                            >
                              Cancel
                            </button>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            type="button"
                            variant="primary"
                            size="sm"
                            loading={
                              createAndLinkMutation.isPending &&
                              createAndLinkMutation.variables === latest.id
                            }
                            data-testid={`create-link-doc-${latest.id}`}
                            onClick={() => createAndLinkMutation.mutate(latest.id)}
                          >
                            <Plus className="h-3.5 w-3.5" />
                            <span>
                              {suggestedName
                                ? `Create New "${suggestedName}"`
                                : 'Create New Account'}
                            </span>
                          </Button>
                          <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                            Creates a new account from this statement and syncs matching documents.
                          </span>
                        </div>

                        {householdAccounts.length > 0 && (
                          <div className="pt-1 border-t space-y-1.5" style={{ borderColor: 'var(--border-subtle)' }}>
                            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                              Or link to an existing account:
                            </div>
                            <div className="flex flex-wrap items-center gap-2">
                              <div className="w-56">
                                <Select
                                  compact
                                  aria-label={`Link account for ${latest.title}`}
                                  value={linkAccountByDoc[latest.id] ?? ''}
                                  onChange={(e) =>
                                    setLinkAccountByDoc((prev) => ({
                                      ...prev,
                                      [latest.id]: e.target.value,
                                    }))
                                  }
                                >
                                  <option value="">Select an existing account…</option>
                                  {householdAccounts.map((a) => (
                                    <option key={a.id} value={a.id}>
                                      {a.name}
                                      {a.mask_last4 ? ` (••${a.mask_last4})` : ''}
                                    </option>
                                  ))}
                                </Select>
                              </div>
                              <Button
                                type="button"
                                variant="secondary"
                                size="sm"
                                disabled={!linkAccountByDoc[latest.id]}
                                loading={linkAccountMutation.isPending}
                                data-testid={`link-sync-doc-${latest.id}`}
                                onClick={() => {
                                  const acctId = linkAccountByDoc[latest.id];
                                  if (acctId) {
                                    linkAccountMutation.mutate({ docId: latest.id, accountId: acctId });
                                  }
                                }}
                              >
                                Link Existing
                              </Button>
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    data-testid={`preview-doc-${latest.id}`}
                    onClick={() => setPreviewDocId(latest.id)}
                    className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--brand-primary)' }}
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>Preview</span>
                  </button>
                  <button
                    type="button"
                    data-testid={`reanalyze-doc-${latest.id}`}
                    disabled={reanalyzeOne.isPending}
                    onClick={() => reanalyzeOne.mutate(latest.id)}
                    className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <RefreshCw className={`h-3 w-3 ${reanalyzeOne.isPending ? 'animate-spin' : ''}`} />
                    <span>Re-analyze</span>
                  </button>
                  {versions.length > 1 && (
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedSeries((prev) => ({ ...prev, [seriesKey]: !isExpanded }))
                      }
                      className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                    >
                      <History className="h-3.5 w-3.5" />
                      <span>{versions.length} versions</span>
                      <ChevronDown className={`h-3 w-3 transition-transform ${isExpanded ? 'rotate-180' : ''}`} />
                    </button>
                  )}
                  {latest.owner_user_id === currentUserId && (
                    <button
                      type="button"
                      aria-label={`Delete ${latest.title}`}
                      onClick={() => deleteDoc.mutate(latest.id)}
                      className="p-1.5 rounded-lg border cursor-pointer"
                      style={{ borderColor: 'var(--border-subtle)', color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>

              {/* Collapsible Tax Packet Sub-Documents & Insights Drawer (v2.27.0) */}
              {(() => {
                const pkt = parseDocumentTaxPacket(latest);
                if (!pkt) return null;
                const drawerOpen = !!expandedTaxPackets[latest.id];
                const yearLabel = pkt.tax_year ?? latest.document_date.slice(0, 4);
                return (
                  <div
                    className="rounded-xl border"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <button
                      type="button"
                      data-testid={`tax-packet-toggle-${latest.id}`}
                      onClick={() =>
                        setExpandedTaxPackets((prev) => ({ ...prev, [latest.id]: !drawerOpen }))
                      }
                      className="w-full flex items-center justify-between gap-2 px-3 py-2 text-xs font-semibold cursor-pointer"
                      style={{ color: 'var(--text-primary)' }}
                    >
                      <span>
                        Sub-Documents &amp; Insights ({pkt.sub_documents.length} forms · Tax{' '}
                        {yearLabel})
                      </span>
                      <ChevronDown
                        className={`h-3.5 w-3.5 transition-transform ${drawerOpen ? 'rotate-180' : ''}`}
                      />
                    </button>
                    {drawerOpen && (
                      <div
                        data-testid={`tax-packet-drawer-${latest.id}`}
                        className="p-3 pt-1 space-y-3 border-t"
                        style={{ borderColor: 'var(--border-subtle)' }}
                      >
                        <TaxPacketInsightsList
                          documentId={latest.id}
                          insights={pkt.insights}
                        />
                        <TaxSubDocumentsList
                          documentId={latest.id}
                          subDocuments={pkt.sub_documents}
                          compact
                        />
                      </div>
                    )}
                  </div>
                );
              })()}

              {/* Dated Version History */}
              {isExpanded && versions.length > 1 && (
                <div
                  className="rounded-xl border p-3 space-y-1.5 text-xs"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                    Version History ({seriesKey})
                  </div>
                  {versions.map((v) => (
                    <div key={v.id} className="flex items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => setPreviewDocId(v.id)}
                        className="text-left hover:underline cursor-pointer"
                      >
                        <strong>v{v.version_number}</strong> · {v.document_date} · {v.filename}
                      </button>
                      {v.owner_user_id === currentUserId && (
                        <button
                          type="button"
                          onClick={() => deleteDoc.mutate(v.id)}
                          className="text-[11px] underline cursor-pointer"
                          style={{ color: 'var(--status-error)' }}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Notes & Agent Directives */}
              <div className="pt-2 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
                {latest.notes.map((n) => (
                  <div
                    key={n.id}
                    className="flex items-start justify-between gap-2 rounded-lg px-3 py-2 text-xs"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                        >
                          {DIRECTIVE_LABELS[n.directive_tag]}
                        </span>
                        {n.author_display_name && (
                          <span style={{ color: 'var(--text-muted)' }}>{n.author_display_name}</span>
                        )}
                      </div>
                      <div>{n.note_text}</div>
                    </div>
                    {(n.author_user_id === currentUserId || latest.owner_user_id === currentUserId) && (
                      <button
                        type="button"
                        aria-label="Delete note"
                        onClick={() => deleteNote.mutate({ docId: latest.id, noteId: n.id })}
                        className="p-1 cursor-pointer"
                        style={{ color: 'var(--status-error)' }}
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                ))}

                <div className="flex flex-wrap items-center gap-2">
                  <div className="flex-1 min-w-[180px]">
                    <TextInput
                      compact
                      placeholder="Add a note or agent directive (indexed for RAG)..."
                      value={draft.text}
                      onChange={(e) =>
                        setNoteDrafts((prev) => ({
                          ...prev,
                          [latest.id]: { ...draft, text: e.target.value },
                        }))
                      }
                    />
                  </div>
                  <Select
                    compact
                    value={draft.tag}
                    onChange={(e) =>
                      setNoteDrafts((prev) => ({
                        ...prev,
                        [latest.id]: { ...draft, tag: e.target.value as DirectiveTag },
                      }))
                    }
                  >
                    {Object.entries(DIRECTIVE_LABELS).map(([k, lbl]) => (
                      <option key={k} value={k}>
                        {lbl}
                      </option>
                    ))}
                  </Select>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    disabled={!draft.text.trim()}
                    loading={addNote.isPending}
                    onClick={() =>
                      addNote.mutate({ docId: latest.id, text: draft.text.trim(), tag: draft.tag })
                    }
                  >
                    <MessageSquarePlus className="h-3.5 w-3.5" />
                    <span>Add Note</span>
                  </Button>
                </div>
              </div>
            </article>
          );
        })}

        {groupedSeries.length === 0 && !docsQuery.isLoading && (
          <div
            className="rounded-[14px] border border-dashed p-8 text-center text-xs"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
          >
            No documents in this view yet. Drag &amp; drop a PDF, CSV, or note above to build your encrypted vault.
          </div>
        )}
      </div>

      <DocumentPreviewModal documentId={previewDocId} onClose={() => setPreviewDocId(null)} />
    </div>
  );
}
