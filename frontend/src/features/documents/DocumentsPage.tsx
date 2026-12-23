import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { DatePicker } from '../../components/ui/DatePicker';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ChevronRight,
  Folder,
  FolderPlus,
  LayoutGrid,
  List,
  MoreVertical,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  BatchDocumentUploadResponseSchema,
  CreateAndLinkAccountResponseSchema,
  DocumentsListResponseSchema,
  ReanalyzeDocumentsResponseSchema,
  VaultDocumentDTOSchema,
  VaultFolderDTOSchema,
  VaultFoldersListResponseSchema,
  VaultInsightsResponseSchema,
  type BatchDocumentUploadResponse,
  type DocumentCategory,
  type ReanalyzeDocumentsResponse,
  type VaultDocumentDTO,
  type VaultFolderDTO,
} from '../../types/api';
import type { NavRoute } from '../../components/layout/AppShell';
import { useUiStore } from '../../stores/ui-store';
import { Button } from '../../components/ui/Button';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { PendingActionsCard } from '../../components/widgets/PendingActionsCard';
import { VAULT_CATEGORIES, VaultDocumentCard } from './VaultDocumentCard';

export function DocumentsPage({
  currentUserId,
  onNavigate,
}: {
  currentUserId: string;
  onNavigate?: ((route: NavRoute) => void) | undefined;
}) {
  const scope = useUiStore((s) => s.scope);
  const focusDocumentId = useUiStore((s) => s.focusDocumentId);
  const setFocusDocumentId = useUiStore((s) => s.setFocusDocumentId);
  const setPendingAdvisorPrompt = useUiStore((s) => s.setPendingAdvisorPrompt);
  const queryClient = useQueryClient();

  const [categoryFilter, setCategoryFilter] = useState<'all' | DocumentCategory>('all');
  const [searchQ, setSearchQ] = useState('');
  const [highlightedDocId, setHighlightedDocId] = useState<string | null>(null);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [activeFolderId, setActiveFolderId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<'grid' | 'list'>(() => {
    try {
      const saved = localStorage.getItem('fin:vault:viewMode');
      return saved === 'list' ? 'list' : 'grid';
    } catch {
      return 'grid';
    }
  });
  const [newFolderOpen, setNewFolderOpen] = useState(false);
  const [newFolderName, setNewFolderName] = useState('');
  const [newFolderColor, setNewFolderColor] = useState('#2563eb');
  const [folderMenuId, setFolderMenuId] = useState<string | null>(null);
  const [renamingFolderId, setRenamingFolderId] = useState<string | null>(null);
  const [renameFolderDraft, setRenameFolderDraft] = useState('');
  const [dragOverTarget, setDragOverTarget] = useState<string | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem('fin:vault:viewMode', viewMode);
    } catch {
      // Ignore storage errors in restricted contexts
    }
  }, [viewMode]);

  useEffect(() => {
    if (!focusDocumentId) return;
    setHighlightedDocId(focusDocumentId);
    setPreviewDocId(focusDocumentId);
    setFocusDocumentId(null);
  }, [focusDocumentId, setFocusDocumentId]);

  // Upload state (zero-input by default; optional metadata behind Options toggle)
  const [showUploadOptions, setShowUploadOptions] = useState(false);
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [uploadTitle, setUploadTitle] = useState('');
  const [uploadCategory, setUploadCategory] = useState<'auto' | DocumentCategory>('auto');
  const [uploadDate, setUploadDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [uploadSeriesKey, setUploadSeriesKey] = useState('');
  const [uploadVisibility, setUploadVisibility] = useState<'household' | 'private'>('household');
  const [batchResult, setBatchResult] = useState<BatchDocumentUploadResponse | null>(null);
  const [reanalyzeResult, setReanalyzeResult] = useState<ReanalyzeDocumentsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const autoUploadingRef = useRef(false);
  const vaultFileInputRef = useRef<HTMLInputElement | null>(null);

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

  const insightsQuery = useQuery({
    queryKey: ['documents', 'insights', scope],
    queryFn: () =>
      apiRequest(`/api/v1/documents/insights?scope=${scope}`, {
        schema: VaultInsightsResponseSchema,
      }),
  });

  const foldersQuery = useQuery({
    queryKey: ['documents', 'folders', scope],
    queryFn: () =>
      apiRequest(`/api/v1/documents/folders?scope=${scope}`, {
        schema: VaultFoldersListResponseSchema,
      }),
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
    mutationFn: async (filesOverride?: File[]) => {
      const filesToUpload = filesOverride ?? uploadFiles;
      if (filesToUpload.length === 0) throw new Error('Select at least one file.');

      // Single file with explicit category & custom title/series uses single upload endpoint
      if (
        filesToUpload.length === 1 &&
        uploadCategory !== 'auto' &&
        (uploadTitle.trim() || uploadSeriesKey.trim())
      ) {
        const fd = new FormData();
        fd.append('file', filesToUpload[0]!);
        fd.append('category', uploadCategory);
        fd.append('document_date', uploadDate);
        fd.append('visibility', uploadVisibility);
        if (uploadTitle.trim()) fd.append('title', uploadTitle.trim());
        if (uploadSeriesKey.trim()) fd.append('series_key', uploadSeriesKey.trim());
        if (activeFolderId) fd.append('folder_id', activeFolderId);

        const created = await apiRequest('/api/v1/documents/upload', {
          method: 'POST',
          formData: fd,
          schema: VaultDocumentDTOSchema,
        });
        return { kind: 'single' as const, doc: created };
      }

      const fd = new FormData();
      for (const f of filesToUpload) {
        fd.append('files', f);
      }
      fd.append('category', uploadCategory);
      fd.append('visibility', uploadVisibility);
      fd.append('document_date', uploadDate);
      if (activeFolderId) fd.append('folder_id', activeFolderId);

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
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Upload failed.'),
    onSettled: () => {
      autoUploadingRef.current = false;
    },
  });

  const addNote = useMutation({
    mutationFn: ({ docId, text }: { docId: string; text: string }) =>
      apiRequest(`/api/v1/documents/${docId}/notes`, {
        method: 'POST',
        body: { note_text: text, directive_tag: 'general' },
      }),
    onSuccess: () => invalidateDocs(),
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
    onSuccess: (res) => {
      setError(null);
      setReanalyzeResult(res);
      setStatusMsg('Linked document to account and synced.');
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
    onSuccess: (res) => {
      setError(null);
      setReanalyzeResult(res.reanalyze);
      const syncedCount = res.reanalyze.updated || res.reanalyze.scanned || 1;
      setStatusMsg(
        `Created "${res.account.name}" and synced ${syncedCount} document${syncedCount === 1 ? '' : 's'}.`,
      );
      invalidateDocs();
      void queryClient.invalidateQueries({ queryKey: ['overview'] });
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : 'Failed to create and link account.'),
  });

  const createFolderMutation = useMutation({
    mutationFn: ({ name, color }: { name: string; color: string }) =>
      apiRequest('/api/v1/documents/folders', {
        method: 'POST',
        body: { name, parent_id: activeFolderId, color },
        schema: VaultFolderDTOSchema,
      }),
    onSuccess: () => {
      setNewFolderName('');
      setNewFolderOpen(false);
      void queryClient.invalidateQueries({ queryKey: ['documents', 'folders'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create folder.'),
  });

  const renameFolderMutation = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      apiRequest(`/api/v1/documents/folders/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: { name },
      }),
    onSuccess: () => {
      setRenamingFolderId(null);
      setFolderMenuId(null);
      void queryClient.invalidateQueries({ queryKey: ['documents', 'folders'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to rename folder.'),
  });

  const deleteFolderMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/documents/folders/${encodeURIComponent(id)}`, {
        method: 'DELETE',
      }),
    onSuccess: (_res, id) => {
      if (activeFolderId === id) setActiveFolderId(null);
      setFolderMenuId(null);
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to delete folder.'),
  });

  const moveDocMutation = useMutation({
    mutationFn: ({ docId, folderId }: { docId: string; folderId: string | null }) =>
      apiRequest(`/api/v1/documents/${encodeURIComponent(docId)}`, {
        method: 'PATCH',
        body: { folder_id: folderId },
      }),
    onSuccess: () => {
      invalidateDocs();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to move document.'),
  });

  const householdAccounts = accountsQuery.data?.accounts ?? [];
  const allDocs = docsQuery.data?.documents ?? [];
  const allFolders: VaultFolderDTO[] = foldersQuery.data?.folders ?? [];
  const folderMap = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);
  const isCrossFolderSearch = Boolean(searchQ.trim()) || categoryFilter !== 'all';

  const breadcrumbTrail = useMemo(() => {
    const trail: VaultFolderDTO[] = [];
    let cursor = activeFolderId ? folderMap.get(activeFolderId) ?? null : null;
    const seen = new Set<string>();
    while (cursor && !seen.has(cursor.id)) {
      seen.add(cursor.id);
      trail.unshift(cursor);
      cursor = cursor.parent_id ? folderMap.get(cursor.parent_id) ?? null : null;
    }
    return trail;
  }, [activeFolderId, folderMap]);

  const childFolders = useMemo(
    () =>
      isCrossFolderSearch
        ? []
        : allFolders.filter((f) => (f.parent_id ?? null) === activeFolderId),
    [allFolders, activeFolderId, isCrossFolderSearch],
  );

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

  const handleFilesSelected = (files: File[]) => {
    setUploadFiles(files);
    if (!showUploadOptions && files.length > 0 && !autoUploadingRef.current && !uploadDoc.isPending) {
      autoUploadingRef.current = true;
      setError(null);
      setStatusMsg(null);
      uploadDoc.mutate(files);
    }
  };

  const handleUploadSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    uploadDoc.mutate(undefined);
  };

  return (
    <div className="space-y-5">
      {/* Document Clarifications */}
      <PendingActionsCard scope={scope} filterKind="clarification" />

      {/* Proactive Vault Intelligence */}
      {(insightsQuery.data?.insights.length ?? 0) > 0 && (
        <section
          data-testid="vault-intelligence-card"
          className="rounded-[14px] border p-4 space-y-2.5"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <Sparkles className="h-3.5 w-3.5" style={{ color: 'var(--brand-primary)' }} />
              <span>Vault Intelligence</span>
            </div>
            {insightsQuery.data?.summary && (
              <span className="text-[11px] tabular-nums" style={{ color: 'var(--text-muted)' }}>
                {insightsQuery.data.summary.total_docs} docs
                {insightsQuery.data.summary.ocr_count > 0
                  ? ` · ${insightsQuery.data.summary.ocr_count} OCR`
                  : ''}
              </span>
            )}
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {insightsQuery.data!.insights.slice(0, 3).map((ins) => (
              <div
                key={ins.id}
                className="rounded-xl border p-3 flex flex-col justify-between gap-2 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="space-y-0.5">
                  <div className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                    {ins.title}
                  </div>
                  <div className="text-[11px] leading-snug" style={{ color: 'var(--text-secondary)' }}>
                    {ins.detail}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {ins.id === 'vault-unrouted-statements' && unroutedDocs.length > 0 && (
                    <button
                      type="button"
                      data-testid="vault-insight-analyze-btn"
                      disabled={reanalyzeAll.isPending}
                      onClick={() => reanalyzeAll.mutate()}
                      className="rounded-full px-2.5 py-1 text-[11px] font-semibold text-white cursor-pointer disabled:opacity-50"
                      style={{ backgroundColor: 'var(--brand-primary)' }}
                    >
                      {reanalyzeAll.isPending ? 'Analyzing…' : 'Analyze & Incorporate'}
                    </button>
                  )}
                  {(ins.action_kind === 'ask_advisor' || ins.advisor_prompt) && onNavigate ? (
                    <button
                      type="button"
                      data-testid={`vault-insight-ask-${ins.id}`}
                      onClick={() => {
                        setPendingAdvisorPrompt(
                          ins.advisor_prompt ??
                            `Help me review this vault insight: ${ins.title}. ${ins.detail}`,
                        );
                        onNavigate('advisor');
                      }}
                      className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {ins.action_label}
                    </button>
                  ) : ins.action_kind === 'upload' ? (
                    <button
                      type="button"
                      data-testid={`vault-insight-upload-${ins.id}`}
                      onClick={() => vaultFileInputRef.current?.click()}
                      className="rounded-full px-2.5 py-1 text-[11px] font-semibold text-white cursor-pointer"
                      style={{ backgroundColor: 'var(--brand-primary)' }}
                    >
                      {ins.action_label || 'Upload Paystub'}
                    </button>
                  ) : ins.action_kind === 'open_document' && ins.document_id ? (
                    <button
                      type="button"
                      onClick={() => setPreviewDocId(ins.document_id ?? null)}
                      className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {ins.action_label}
                    </button>
                  ) : null}
                  {(ins.id === 'vault-missing-prior-return' || ins.id === 'vault-stale-statement') && (
                    <button
                      type="button"
                      onClick={() => vaultFileInputRef.current?.click()}
                      className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        color: 'var(--text-primary)',
                      }}
                    >
                      Upload
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Unrouted Documents Callout Banner (hidden when Vault Intelligence is already shown) */}
      {unroutedDocs.length > 0 && (insightsQuery.data?.insights.length ?? 0) === 0 && (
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

      {/* Zero-Input One-Step Upload */}
      <section
        className="rounded-[14px] border p-4 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Document Vault</h2>
          <button
            type="button"
            data-testid="vault-upload-options-toggle"
            aria-expanded={showUploadOptions}
            onClick={() => setShowUploadOptions((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
            style={{
              borderColor: showUploadOptions ? 'var(--brand-primary)' : 'var(--border-subtle)',
              backgroundColor: showUploadOptions ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              color: showUploadOptions ? 'var(--brand-primary)' : 'var(--text-secondary)',
            }}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>Options</span>
          </button>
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
          <label
            className="sm:hidden flex items-center justify-between gap-2 rounded-xl border border-dashed px-3.5 py-3 text-xs font-medium cursor-pointer"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface-subtle)',
              color: 'var(--text-primary)',
            }}
          >
            <span>{uploadDoc.isPending ? 'Uploading to vault…' : '+ Add files to Vault'}</span>
            <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              PDF · XLSX · CSV
            </span>
            <input
              ref={vaultFileInputRef}
              type="file"
              multiple
              accept=".pdf,.xlsx,.csv,.tsv,.docx,.txt,.md,.json,.html,.htm,.ofx,.qfx,.png,.jpg,.jpeg,.webp,.gif,.heic,.tiff,.bmp"
              disabled={uploadDoc.isPending}
              onChange={(e) => {
                const picked = Array.from(e.target.files ?? []);
                if (picked.length > 0) handleFilesSelected(picked);
                e.currentTarget.value = '';
              }}
              className="sr-only"
            />
          </label>
          <div className="hidden sm:block">
            <FileDropzone
              multiple
              maxFiles={20}
              accept=".pdf,.xlsx,.csv,.tsv,.docx,.txt,.md,.json,.html,.htm,.ofx,.qfx,.png,.jpg,.jpeg,.webp,.gif,.heic,.tiff,.bmp"
              selectedFile={null}
              selectedFiles={uploadFiles}
              disabled={uploadDoc.isPending}
              testId="vault-doc-dropzone"
              label={uploadDoc.isPending ? 'Uploading to vault…' : '+ Add files'}
              hint="Drop PDF, XLSX, DOCX, CSV, OFX, TXT, MD, or images"
              onFileSelect={() => {}}
              onFilesSelect={handleFilesSelected}
            />
          </div>

          {showUploadOptions && (
            <div className="space-y-3 pt-1">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <TextInput
                  label="Title (optional)"
                  placeholder="Auto from filename"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                />
                <Select
                  label="Category"
                  value={uploadCategory}
                  onChange={(e) => setUploadCategory(e.target.value as 'auto' | DocumentCategory)}
                >
                  <option value="auto">Auto-detect</option>
                  {VAULT_CATEGORIES.filter((c) => c.value !== 'all').map((c) => (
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
                  label="Series Key (optional)"
                  placeholder="Auto-grouped"
                  value={uploadSeriesKey}
                  onChange={(e) => setUploadSeriesKey(e.target.value)}
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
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
                    <span>Re-analyze All</span>
                  </Button>
                </div>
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
                  {uploadFiles.length > 0 ? `Upload ${uploadFiles.length}` : 'Upload'}
                </Button>
              </div>
            </div>
          )}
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
                              VAULT_CATEGORIES.find((c) => c.value === r.detected_category)?.label ??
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
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-center gap-1.5 text-xs overflow-x-auto no-scrollbar flex-nowrap pb-1 pr-4">
          {VAULT_CATEGORIES.map((c) => (
            <button
              key={c.value}
              type="button"
              onClick={() => setCategoryFilter(c.value)}
              className="rounded-full px-3 py-1 font-medium cursor-pointer whitespace-nowrap shrink-0"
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

        <div className="flex flex-col sm:flex-row sm:items-center gap-2 w-full sm:w-auto shrink-0">
          {unroutedDocs.length > 0 &&
            !(insightsQuery.data?.insights ?? []).some((i) => i.id === 'vault-unrouted-statements') && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={reanalyzeAll.isPending}
                onClick={() => reanalyzeAll.mutate()}
                data-testid="analyze-incorporate-btn"
              >
                Analyze &amp; Incorporate ({unroutedDocs.length})
              </Button>
            )}
          <div className="relative w-full sm:w-56">
            <Search
              className="h-3.5 w-3.5 absolute left-3 top-1/2 -translate-y-1/2"
              style={{ color: 'var(--text-muted)' }}
            />
            <input
              type="text"
              data-testid="vault-search-input"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="Search Vault…"
              className="w-full min-h-[40px] sm:min-h-0 rounded-lg border pl-8 pr-8 py-2 sm:py-1.5 text-sm sm:text-xs text-slate-900 dark:text-slate-100"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
            />
            {searchQ && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setSearchQ('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                ×
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Google Drive-style Folder & View Toolbar */}
      <div
        className="rounded-[14px] border p-3.5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <nav aria-label="Vault folder breadcrumbs" className="flex flex-wrap items-center gap-1 text-xs">
            <button
              type="button"
              data-testid="vault-breadcrumb-root"
              onClick={() => setActiveFolderId(null)}
              onDragOver={(e) => {
                e.preventDefault();
                setDragOverTarget('root');
              }}
              onDragLeave={() => setDragOverTarget(null)}
              onDrop={(e) => {
                e.preventDefault();
                setDragOverTarget(null);
                const docId = e.dataTransfer.getData('text/fin-doc-id');
                if (docId) moveDocMutation.mutate({ docId, folderId: null });
              }}
              className={`rounded-md px-2 py-1 font-semibold cursor-pointer transition-colors ${
                dragOverTarget === 'root' ? 'ring-2 ring-blue-500' : ''
              }`}
              style={{
                backgroundColor: activeFolderId === null ? 'var(--brand-subtle)' : 'transparent',
                color: activeFolderId === null ? 'var(--brand-primary)' : 'var(--text-primary)',
              }}
            >
              My Vault
            </button>
            {breadcrumbTrail.map((crumb) => (
              <span key={crumb.id} className="inline-flex items-center gap-1">
                <ChevronRight className="h-3.5 w-3.5" style={{ color: 'var(--text-muted)' }} />
                <button
                  type="button"
                  onClick={() => setActiveFolderId(crumb.id)}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOverTarget(crumb.id);
                  }}
                  onDragLeave={() => setDragOverTarget(null)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOverTarget(null);
                    const docId = e.dataTransfer.getData('text/fin-doc-id');
                    if (docId) moveDocMutation.mutate({ docId, folderId: crumb.id });
                  }}
                  className={`rounded-md px-2 py-1 font-semibold cursor-pointer ${
                    dragOverTarget === crumb.id ? 'ring-2 ring-blue-500' : ''
                  }`}
                  style={{
                    backgroundColor: activeFolderId === crumb.id ? 'var(--brand-subtle)' : 'transparent',
                    color: activeFolderId === crumb.id ? 'var(--brand-primary)' : 'var(--text-primary)',
                  }}
                >
                  {crumb.name}
                </button>
              </span>
            ))}
          </nav>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="new-folder-btn"
              onClick={() => setNewFolderOpen((v) => !v)}
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>+ New Folder</span>
            </Button>
            <div
              className="inline-flex rounded-lg border p-0.5"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <button
                type="button"
                data-testid="vault-view-grid"
                aria-label="Grid view"
                onClick={() => setViewMode('grid')}
                className="rounded-md p-1.5 cursor-pointer"
                style={{
                  backgroundColor: viewMode === 'grid' ? 'var(--bg-surface)' : 'transparent',
                  color: viewMode === 'grid' ? 'var(--brand-primary)' : 'var(--text-muted)',
                }}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                data-testid="vault-view-list"
                aria-label="List view"
                onClick={() => setViewMode('list')}
                className="rounded-md p-1.5 cursor-pointer"
                style={{
                  backgroundColor: viewMode === 'list' ? 'var(--bg-surface)' : 'transparent',
                  color: viewMode === 'list' ? 'var(--brand-primary)' : 'var(--text-muted)',
                }}
              >
                <List className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {newFolderOpen && (
          <form
            data-testid="new-folder-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (!newFolderName.trim()) return;
              createFolderMutation.mutate({ name: newFolderName.trim(), color: newFolderColor });
            }}
            className="flex flex-wrap items-center gap-2 pt-2 border-t text-xs"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <input
              type="text"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              placeholder="Folder name (e.g. 2026 Taxes)"
              aria-label="New folder name"
              className="rounded-lg border px-2.5 py-1.5 text-xs flex-1 min-w-[160px]"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
            />
            <div className="flex items-center gap-1">
              {['#2563eb', '#1D6F42', '#d97706', '#7c3aed', '#64748b'].map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-label={`Color ${c}`}
                  onClick={() => setNewFolderColor(c)}
                  className={`h-5 w-5 rounded-full cursor-pointer ${
                    newFolderColor === c ? 'ring-2 ring-offset-1 ring-slate-900 dark:ring-white' : ''
                  }`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
            <Button type="submit" size="sm" loading={createFolderMutation.isPending} data-testid="create-folder-submit">
              Create
            </Button>
          </form>
        )}

        {childFolders.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 pt-1" data-testid="vault-folders-grid">
            {childFolders.map((folder) => {
              const count =
                folder.doc_count ??
                allDocs.filter((d) => (d.folder_id ?? null) === folder.id).length;
              return (
                <div
                  key={folder.id}
                  data-testid={`vault-folder-tile-${folder.id}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOverTarget(folder.id);
                  }}
                  onDragLeave={() => setDragOverTarget(null)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOverTarget(null);
                    const docId = e.dataTransfer.getData('text/fin-doc-id');
                    if (docId) moveDocMutation.mutate({ docId, folderId: folder.id });
                  }}
                  className={`relative rounded-xl border p-2.5 flex items-center justify-between gap-2 transition-colors ${
                    dragOverTarget === folder.id ? 'ring-2 ring-blue-500 bg-blue-50/40 dark:bg-blue-950/30' : ''
                  }`}
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
                  {renamingFolderId === folder.id ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (renameFolderDraft.trim()) {
                          renameFolderMutation.mutate({ id: folder.id, name: renameFolderDraft.trim() });
                        }
                      }}
                      className="flex items-center gap-1 flex-1"
                    >
                      <input
                        type="text"
                        value={renameFolderDraft}
                        onChange={(e) => setRenameFolderDraft(e.target.value)}
                        className="rounded border px-1.5 py-0.5 text-xs flex-1 min-w-0"
                        style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                      />
                      <button type="submit" className="text-[11px] font-semibold cursor-pointer" style={{ color: 'var(--brand-primary)' }}>
                        Save
                      </button>
                    </form>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setActiveFolderId(folder.id)}
                      className="flex items-center gap-2 min-w-0 flex-1 text-left cursor-pointer"
                    >
                      <Folder className="h-4 w-4 shrink-0" style={{ color: folder.color ?? 'var(--brand-primary)' }} />
                      <span className="text-xs font-semibold truncate">{folder.name}</span>
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums shrink-0"
                        style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-muted)' }}
                      >
                        {count}
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label={`Folder actions for ${folder.name}`}
                    onClick={() => setFolderMenuId((prev) => (prev === folder.id ? null : folder.id))}
                    className="p-1 rounded cursor-pointer shrink-0"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    <MoreVertical className="h-3.5 w-3.5" />
                  </button>
                  {folderMenuId === folder.id && (
                    <div
                      className="absolute right-2 top-10 z-20 rounded-lg border py-1 text-xs shadow-md min-w-[110px]"
                      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setRenamingFolderId(folder.id);
                          setRenameFolderDraft(folder.name);
                          setFolderMenuId(null);
                        }}
                        className="block w-full text-left px-3 py-1 hover:bg-black/5 cursor-pointer"
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteFolderMutation.mutate(folder.id)}
                        className="block w-full text-left px-3 py-1 hover:bg-black/5 cursor-pointer"
                        style={{ color: 'var(--status-error)' }}
                      >
                        Delete
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Visual File Previews Gallery or List View */}
      {(() => {
        const visibleSeries = isCrossFolderSearch
          ? groupedSeries
          : groupedSeries.filter(
              ({ latest }) =>
                (latest.folder_id ?? null) === activeFolderId ||
                (activeFolderId === null && latest.folder_id != null && !folderMap.has(latest.folder_id)),
            );

        if (visibleSeries.length === 0) {
          return !docsQuery.isLoading ? (
            <div
              className="rounded-[14px] border border-dashed p-8 text-center text-xs"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
            >
              {activeFolderId
                ? 'This folder is empty. Upload files here or move existing documents into this folder.'
                : childFolders.length > 0 && allDocs.length > 0
                  ? 'All files are organized in folders above.'
                  : 'No documents yet. Drop a PDF, CSV, or statement above to add it to your vault.'}
            </div>
          ) : null;
        }

        if (viewMode === 'list') {
          return (
            <div
              data-testid="vault-list-view"
              className="rounded-[14px] border overflow-x-auto"
              style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
            >
              <table className="w-full text-xs">
                <thead>
                  <tr
                    className="border-b text-left"
                    style={{
                      backgroundColor: 'var(--bg-surface-subtle)',
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    <th className="px-3 py-2 font-semibold">Name</th>
                    <th className="px-3 py-2 font-semibold">Category</th>
                    <th className="px-3 py-2 font-semibold">Date</th>
                    <th className="px-3 py-2 font-semibold text-right">Size</th>
                    <th className="px-3 py-2 font-semibold text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                  {visibleSeries.map(({ seriesKey, latest }) => (
                    <tr key={seriesKey}>
                      <td className="px-3 py-2.5 font-medium max-w-[220px] truncate">
                        <button
                          type="button"
                          onClick={() => setPreviewDocId(latest.id)}
                          className="hover:underline text-left cursor-pointer truncate max-w-full"
                          style={{ color: 'var(--text-primary)' }}
                        >
                          {latest.title}
                        </button>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                        {VAULT_CATEGORIES.find((c) => c.value === latest.category)?.label ?? latest.category}
                      </td>
                      <td className="px-3 py-2.5 tabular-nums whitespace-nowrap" style={{ color: 'var(--text-secondary)' }}>
                        {latest.document_date}
                      </td>
                      <td className="px-3 py-2.5 tabular-nums text-right whitespace-nowrap" style={{ color: 'var(--text-muted)' }}>
                        {Math.max(1, Math.round(latest.byte_size / 1024))} KB
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setPreviewDocId(latest.id)}
                            className="font-semibold cursor-pointer"
                            style={{ color: 'var(--brand-primary)' }}
                          >
                            Open
                          </button>
                          <select
                            aria-label={`Move ${latest.title}`}
                            value={latest.folder_id ?? ''}
                            onChange={(e) =>
                              moveDocMutation.mutate({
                                docId: latest.id,
                                folderId: e.target.value || null,
                              })
                            }
                            className="rounded border px-1.5 py-0.5 text-[11px] max-w-[110px]"
                            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface)' }}
                          >
                            <option value="">Root</option>
                            {allFolders.map((f) => (
                              <option key={f.id} value={f.id}>
                                {f.name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            onClick={() => deleteDoc.mutate(latest.id)}
                            className="font-medium cursor-pointer"
                            style={{ color: 'var(--status-error)' }}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }

        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {visibleSeries.map(({ seriesKey, latest, versions }) => {
              const fName = latest.folder_id ? folderMap.get(latest.folder_id)?.name ?? null : null;
              return (
                <VaultDocumentCard
                  key={seriesKey}
                  seriesKey={seriesKey}
                  latest={latest}
                  versions={versions}
                  currentUserId={currentUserId}
                  isHighlighted={versions.some((v) => v.id === highlightedDocId)}
                  householdAccounts={householdAccounts}
                  folders={allFolders}
                  folderLabel={isCrossFolderSearch ? fName : null}
                  onMoveToFolder={(docId, folderId) => moveDocMutation.mutate({ docId, folderId })}
                  onPreview={(id) => setPreviewDocId(id)}
                  onRename={(docId, title) => renameDoc.mutate({ docId, title })}
                  renamePending={renameDoc.isPending}
                  onDelete={(docId) => deleteDoc.mutate(docId)}
                  onReanalyze={(docId) => reanalyzeOne.mutate(docId)}
                  reanalyzePending={reanalyzeOne.isPending}
                  onAddNote={(docId, text) => addNote.mutate({ docId, text })}
                  addNotePending={addNote.isPending}
                  onDeleteNote={(docId, noteId) => deleteNote.mutate({ docId, noteId })}
                  onCreateAndLink={(docId) => createAndLinkMutation.mutate(docId)}
                  createAndLinkPending={createAndLinkMutation.isPending}
                  createAndLinkDocId={createAndLinkMutation.variables}
                  onLinkAccount={(docId, accountId) => linkAccountMutation.mutate({ docId, accountId })}
                  linkAccountPending={linkAccountMutation.isPending}
                />
              );
            })}
          </div>
        );
      })()}

      <DocumentPreviewModal
        documentId={previewDocId}
        onClose={() => setPreviewDocId(null)}
        onNavigate={onNavigate}
      />
    </div>
  );
}
