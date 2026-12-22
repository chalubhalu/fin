import { useState } from 'react';
import {
  ChevronDown,
  Eye,
  FileSpreadsheet,
  FileText,
  History,
  Lock,
  MessageSquarePlus,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react';
import {
  TaxFiledReturnSchema,
  type AccountDTO,
  type DirectiveTag,
  type DocumentCategory,
  type TaxFiledReturn,
  type VaultDocumentDTO,
  type VaultFolderDTO,
} from '../../types/api';
import { Button } from '../../components/ui/Button';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import {
  TaxPacketInsightsList,
  TaxSubDocumentsList,
} from '../../components/widgets/TaxPacketViewer';

export const VAULT_CATEGORIES: { value: 'all' | DocumentCategory; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'paystubs_w2', label: 'Paystubs & W-2s' },
  { value: 'tax_returns', label: 'Tax Returns' },
  { value: 'bank_credit_statements', label: 'Bank & Card' },
  { value: 'portfolio_statements', label: 'Portfolio' },
  { value: 'insurance_benefits', label: 'Insurance & Benefits' },
  { value: 'other', label: 'Other' },
];

const DIRECTIVE_LABELS: Record<DirectiveTag, string> = {
  general: 'General',
  tax_hint: 'Tax Hint',
  cashflow_hint: 'Cashflow Hint',
  forecast_hint: 'Forecast Hint',
  ignore_item: 'Ignore Item',
};

const IMAGE_EXTS = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tiff', 'heic']);
const SPREADSHEET_EXTS = new Set(['csv', 'tsv', 'xlsx']);

function normalizeExt(fileExt: string, filename: string): string {
  const clean = fileExt.replace(/^\./, '').trim().toLowerCase();
  if (clean) return clean;
  const parts = filename.split('.');
  return parts.length > 1 ? parts[parts.length - 1]!.toLowerCase() : 'file';
}

function formatByteSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function parseDocumentTaxPacket(doc: VaultDocumentDTO): TaxFiledReturn | null {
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

interface VaultDocumentCardProps {
  seriesKey: string;
  latest: VaultDocumentDTO;
  versions: VaultDocumentDTO[];
  currentUserId: string;
  isHighlighted: boolean;
  householdAccounts: AccountDTO[];
  onPreview: (docId: string) => void;
  onRename: (docId: string, title: string) => void;
  renamePending: boolean;
  onDelete: (docId: string) => void;
  onReanalyze: (docId: string) => void;
  reanalyzePending: boolean;
  onAddNote: (docId: string, text: string) => void;
  addNotePending: boolean;
  onDeleteNote: (docId: string, noteId: string) => void;
  onCreateAndLink: (docId: string) => void;
  createAndLinkPending: boolean;
  createAndLinkDocId: string | undefined;
  onLinkAccount: (docId: string, accountId: string) => void;
  linkAccountPending: boolean;
  folders?: VaultFolderDTO[];
  folderLabel?: string | null;
  onMoveToFolder?: (docId: string, folderId: string | null) => void;
}

export function VaultDocumentCard({
  seriesKey,
  latest,
  versions,
  currentUserId,
  isHighlighted,
  householdAccounts,
  onPreview,
  onRename,
  renamePending,
  onDelete,
  onReanalyze,
  reanalyzePending,
  onAddNote,
  addNotePending,
  onDeleteNote,
  onCreateAndLink,
  createAndLinkPending,
  createAndLinkDocId,
  onLinkAccount,
  linkAccountPending,
  folders = [],
  folderLabel = null,
  onMoveToFolder,
}: VaultDocumentCardProps) {
  const [isRenaming, setIsRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState('');
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteDraft, setNoteDraft] = useState('');
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [taxDrawerOpen, setTaxDrawerOpen] = useState(false);
  const [editingLink, setEditingLink] = useState(false);
  const [selectedLinkAccountId, setSelectedLinkAccountId] = useState('');
  const [thumbFailed, setThumbFailed] = useState(false);
  const [imageStage, setImageStage] = useState<'thumb' | 'content' | 'fallback'>('thumb');

  const ext = normalizeExt(latest.file_ext, latest.filename);
  const isPdf = ext === 'pdf';
  const isImage = IMAGE_EXTS.has(ext);
  const isSpreadsheet = SPREADSHEET_EXTS.has(ext);
  const previewThumbOverride = latest.preview_thumbnail_data_url ?? null;
  const hasPreviewRows = Boolean(latest.preview_rows && latest.preview_rows.length > 0);
  const categoryLabel =
    VAULT_CATEGORIES.find((c) => c.value === latest.category)?.label ?? latest.category;
  const taxPacket = parseDocumentTaxPacket(latest);
  const rawLinkedId =
    latest.structured_summary?.['linked_account_id'] ?? latest.structured_summary?.['account_id'];
  const linkedAccountId = typeof rawLinkedId === 'string' ? rawLinkedId : null;
  const linkedAccount = linkedAccountId
    ? householdAccounts.find((a) => a.id === linkedAccountId) ?? null
    : null;

  const ingestedTxns = latest.structured_summary?.['ingested_txns'];
  const holdingsCount = latest.structured_summary?.['holdings_count'];
  const taxYearSummary = latest.structured_summary?.['tax_year'];

  const activeClarifications = (latest.pending_clarifications ?? []).filter(
    (c) => !(linkedAccount !== null && /could not match/i.test(c)),
  );

  const submitNote = () => {
    const trimmed = noteDraft.trim();
    if (!trimmed || addNotePending) return;
    onAddNote(latest.id, trimmed);
    setNoteDraft('');
  };

  return (
    <article
      data-testid={`doc-series-${seriesKey}`}
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData('text/fin-doc-id', latest.id);
        e.dataTransfer.effectAllowed = 'move';
      }}
      className="rounded-[14px] border flex flex-col overflow-hidden"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: isHighlighted ? 'var(--brand-primary)' : 'var(--border-subtle)',
        boxShadow: 'var(--shadow-card)',
      }}
    >
      {/* Visual Preview Thumbnail */}
      <div
        className="relative h-44 w-full overflow-hidden border-b"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: 'var(--bg-surface-subtle)',
        }}
      >
        {isPdf && (previewThumbOverride || latest.has_raw_file !== false) && !thumbFailed ? (
          <img
            src={previewThumbOverride ?? `/api/v1/documents/${latest.id}/thumbnail`}
            alt={latest.title}
            loading="lazy"
            onError={() => setThumbFailed(true)}
            className="w-full h-full object-cover object-top bg-white"
          />
        ) : isImage && (previewThumbOverride || latest.has_raw_file !== false) && imageStage !== 'fallback' ? (
          <img
            src={
              imageStage === 'thumb'
                ? (previewThumbOverride ?? `/api/v1/documents/${latest.id}/thumbnail`)
                : `/api/v1/documents/${latest.id}/content`
            }
            alt={latest.title}
            loading="lazy"
            onError={() =>
              setImageStage((prev) => (prev === 'thumb' && !previewThumbOverride ? 'content' : 'fallback'))
            }
            className="w-full h-full object-cover object-top bg-white"
          />
        ) : isSpreadsheet && hasPreviewRows ? (
          <div className="h-full w-full flex flex-col bg-white dark:bg-slate-900/60">
            <div
              className="px-2.5 py-1.5 flex items-center justify-between gap-2 border-b"
              style={{ backgroundColor: '#1D6F42', borderColor: '#155432' }}
            >
              <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase text-white tracking-wide">
                <FileSpreadsheet className="h-3 w-3 text-white" />
                {ext.toUpperCase()}
              </span>
              <span className="text-[10px] tabular-nums text-emerald-100">
                {formatByteSize(latest.byte_size)}
              </span>
            </div>
            {latest.preview_banner && (
              <div
                data-testid="card-excel-banner"
                className="px-2.5 py-1 text-[10px] font-medium truncate border-b bg-emerald-50/80 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                {latest.preview_banner}
              </div>
            )}
            <div className="flex-1 overflow-x-auto overflow-y-hidden">
              <table className="w-full text-[10px] border-collapse">
                <thead>
                  <tr className="bg-slate-100 dark:bg-slate-800/80">
                    <th className="w-5 px-1 py-0.5 text-center font-semibold text-slate-400 border-b border-r border-slate-200 dark:border-slate-700">
                      #
                    </th>
                    {Array.from(
                      { length: Math.min(4, Math.max(...latest.preview_rows!.slice(0, 4).map((r) => r.length), 1)) },
                      (_, cIdx) => (
                        <th
                          key={cIdx}
                          className="px-1.5 py-0.5 text-center font-semibold text-slate-500 dark:text-slate-400 border-b border-r border-slate-200 dark:border-slate-700"
                        >
                          {String.fromCharCode(65 + cIdx)}
                        </th>
                      ),
                    )}
                  </tr>
                </thead>
                <tbody>
                  {latest.preview_rows!.slice(0, 4).map((row, rIdx) => (
                    <tr
                      key={rIdx}
                      style={{
                        backgroundColor: rIdx === 0 ? 'rgba(29, 111, 66, 0.08)' : 'transparent',
                        fontWeight: rIdx === 0 ? 600 : 400,
                      }}
                    >
                      <td className="px-1 py-0.5 text-center tabular-nums text-slate-400 bg-slate-50 dark:bg-slate-800/50 border-b border-r border-slate-200 dark:border-slate-700">
                        {rIdx + 1}
                      </td>
                      {row.slice(0, 4).map((cell, cIdx) => (
                        <td
                          key={cIdx}
                          className={`px-1.5 py-0.5 truncate max-w-[78px] border-b border-r border-slate-200 dark:border-slate-700 ${
                            cIdx > 0 && /^[\d$+\-.,%]+$/.test(cell.trim()) ? 'text-right tabular-nums' : 'text-left'
                          }`}
                          style={{
                            color: rIdx === 0 ? '#1D6F42' : 'var(--text-primary)',
                          }}
                        >
                          {cell || '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="h-full w-full p-3.5 flex flex-col justify-between gap-2">
            <div className="flex items-center justify-between gap-2">
              <span
                className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold uppercase"
                style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }}
              >
                {isSpreadsheet ? (
                  <FileSpreadsheet className="h-3 w-3" style={{ color: 'var(--brand-primary)' }} />
                ) : (
                  <FileText className="h-3 w-3" style={{ color: 'var(--brand-primary)' }} />
                )}
                {ext.toUpperCase()}
              </span>
              <span className="text-[10px] tabular-nums" style={{ color: 'var(--text-muted)' }}>
                {formatByteSize(latest.byte_size)}
                {latest.raw_text_char_count > 0
                  ? ` · ${latest.raw_text_char_count.toLocaleString()} chars`
                  : ''}
              </span>
            </div>

            {latest.preview_snippet ? (
              <p
                className="text-[11px] leading-snug line-clamp-4 my-auto"
                style={{ color: 'var(--text-secondary)' }}
              >
                {latest.preview_snippet}
              </p>
            ) : (
              <div className="my-auto text-[11px]" style={{ color: 'var(--text-muted)' }}>
                {latest.filename}
              </div>
            )}

            <div className="flex flex-wrap gap-1.5">
              {typeof taxYearSummary === 'number' && (
                <span
                  className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                  style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                >
                  Tax {taxYearSummary}
                </span>
              )}
              {typeof ingestedTxns === 'number' && ingestedTxns > 0 && (
                <span
                  className="rounded px-1.5 py-0.5 text-[10px] font-medium tabular-nums"
                  style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                >
                  {ingestedTxns} txns
                </span>
              )}
              {typeof holdingsCount === 'number' && holdingsCount > 0 && (
                <span
                  className="rounded px-1.5 py-0.5 text-[10px] font-medium tabular-nums"
                  style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                >
                  {holdingsCount} holdings
                </span>
              )}
            </div>
          </div>
        )}

        {/* Clickable overlay to open full modal preview */}
        <button
          type="button"
          data-testid={`doc-preview-thumb-${latest.id}`}
          aria-label={`Preview ${latest.title}`}
          onClick={() => onPreview(latest.id)}
          className="absolute inset-0 z-20 cursor-pointer bg-transparent hover:bg-black/[0.04] transition-colors"
        />

        {/* Corner indicators */}
        {latest.visibility === 'private' && (
          <span
            className="absolute top-2.5 left-2.5 z-30 pointer-events-none inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium"
            style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
          >
            <Lock className="h-2.5 w-2.5" />
            Private
          </span>
        )}
        {latest.version_number > 1 && (
          <span
            className="absolute top-2.5 right-2.5 z-30 pointer-events-none rounded-full px-2 py-0.5 text-[10px] font-semibold"
            style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
          >
            v{latest.version_number}
          </span>
        )}
      </div>

      {/* Card Content */}
      <div className="p-3.5 flex-1 flex flex-col gap-2.5">
        {/* Title & Meta */}
        <div className="space-y-1 min-w-0">
          {isRenaming ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (renameDraft.trim()) {
                  onRename(latest.id, renameDraft.trim());
                  setIsRenaming(false);
                  setRenameDraft('');
                }
              }}
              className="flex items-center gap-1.5"
            >
              <input
                type="text"
                autoFocus
                aria-label={`Rename ${latest.title}`}
                value={renameDraft}
                onChange={(e) => setRenameDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    setIsRenaming(false);
                    setRenameDraft('');
                  }
                }}
                className="flex-1 min-w-0 rounded-lg border px-2 py-0.5 text-xs font-semibold"
                style={{ borderColor: 'var(--border-strong)' }}
              />
              <button
                type="submit"
                disabled={renamePending || !renameDraft.trim()}
                className="rounded px-2 py-0.5 text-[11px] font-semibold text-white cursor-pointer"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                Save
              </button>
              <button
                type="button"
                onClick={() => {
                  setIsRenaming(false);
                  setRenameDraft('');
                }}
                className="rounded border px-2 py-0.5 text-[11px] cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
              >
                Cancel
              </button>
            </form>
          ) : (
            <div className="flex items-center gap-1.5 min-w-0">
              <button
                type="button"
                onClick={() => onPreview(latest.id)}
                className="text-sm font-semibold truncate text-left hover:underline cursor-pointer min-w-0"
              >
                {latest.title}
              </button>
              {latest.owner_user_id === currentUserId && (
                <button
                  type="button"
                  data-testid={`rename-doc-${latest.id}`}
                  aria-label={`Edit title for ${latest.title}`}
                  onClick={() => {
                    setIsRenaming(true);
                    setRenameDraft(latest.title);
                  }}
                  className="p-1 rounded hover:bg-black/5 cursor-pointer shrink-0"
                  style={{ color: 'var(--text-muted)' }}
                >
                  <Pencil className="h-3 w-3" />
                </button>
              )}
            </div>
          )}

          <div className="text-xs truncate" style={{ color: 'var(--text-muted)' }}>
            {latest.document_date} · {categoryLabel}
            {latest.version_number > 1 ? ` · v${latest.version_number}` : ''}
            {latest.owner_display_name ? ` · ${latest.owner_display_name}` : ''}
          </div>
        </div>

        {/* Quiet status badges only when applicable */}
        {((latest.routed_targets?.length ?? 0) > 0 || Boolean(latest.structured_summary?.['ocr_applied'])) && (
          <div className="flex flex-wrap gap-1.5">
            {Boolean(latest.structured_summary?.['ocr_applied']) && (
              <span
                data-testid={`doc-ocr-${latest.id}`}
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                style={{
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                OCR
              </span>
            )}
            {(latest.routed_targets?.length ?? 0) > 0 && (
              <span
                data-testid={`doc-autofed-${latest.id}`}
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
              >
                Auto-fed → {latest.routed_targets.join(' · ')}
              </span>
            )}
            {taxPacket?.tax_year && (
              <span
                data-testid={`tax-linked-badge-${latest.id}`}
                className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                style={{
                  backgroundColor: 'var(--brand-subtle)',
                  color: 'var(--brand-primary)',
                }}
              >
                Linked to Tax {taxPacket.tax_year}
              </span>
            )}
          </div>
        )}

        {activeClarifications.length > 0 && (
          <div
            className="rounded-lg px-2.5 py-1.5 text-[11px] font-medium"
            style={{ backgroundColor: 'var(--status-stale-bg)', color: 'var(--status-stale)' }}
          >
            Clarification needed: {activeClarifications.join(' ')}
          </div>
        )}

        {/* Linked Account Strip / Unlinked Statement Prompt */}
        {(() => {
          if (linkedAccount && !editingLink) {
            return (
              <div
                data-testid={`linked-account-${latest.id}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <span className="font-semibold truncate" style={{ color: 'var(--text-primary)' }}>
                    {linkedAccount.name}
                    {linkedAccount.mask_last4 ? ` ••${linkedAccount.mask_last4}` : ''}
                  </span>
                  <span
                    className="rounded-full px-1.5 py-0.5 text-[10px] font-medium capitalize"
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
                  onClick={() => setEditingLink(true)}
                  className="text-[11px] font-medium underline cursor-pointer shrink-0"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  Change
                </button>
              </div>
            );
          }

          const isStatementCategory =
            latest.category === 'bank_credit_statements' ||
            latest.category === 'portfolio_statements';
          const showLinkControls = editingLink || isStatementCategory;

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
              className="rounded-xl border p-2.5 space-y-2"
              style={{
                backgroundColor: 'var(--bg-surface-subtle)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className="text-[11px] font-semibold"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  {editingLink ? 'Change linked account' : 'Account not linked yet'}
                </span>
                {editingLink && (
                  <button
                    type="button"
                    onClick={() => setEditingLink(false)}
                    className="text-[11px] font-medium cursor-pointer"
                    style={{ color: 'var(--text-muted)' }}
                  >
                    Cancel
                  </button>
                )}
              </div>

              <Button
                type="button"
                variant="primary"
                size="sm"
                loading={createAndLinkPending && createAndLinkDocId === latest.id}
                data-testid={`create-link-doc-${latest.id}`}
                onClick={() => {
                  onCreateAndLink(latest.id);
                  setEditingLink(false);
                }}
              >
                <Plus className="h-3.5 w-3.5" />
                <span>
                  {suggestedName ? `Create New "${suggestedName}"` : 'Create New Account'}
                </span>
              </Button>

              {householdAccounts.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                  <div className="flex-1 min-w-[140px]">
                    <Select
                      compact
                      aria-label={`Link account for ${latest.title}`}
                      value={selectedLinkAccountId}
                      onChange={(e) => setSelectedLinkAccountId(e.target.value)}
                    >
                      <option value="">Existing account…</option>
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
                    disabled={!selectedLinkAccountId}
                    loading={linkAccountPending}
                    data-testid={`link-sync-doc-${latest.id}`}
                    onClick={() => {
                      if (selectedLinkAccountId) {
                        onLinkAccount(latest.id, selectedLinkAccountId);
                        setEditingLink(false);
                      }
                    }}
                  >
                    Link Existing
                  </Button>
                </div>
              )}
            </div>
          );
        })()}

        {(folderLabel || onMoveToFolder) && (
          <div
            className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t text-[11px]"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            {folderLabel ? (
              <span
                className="rounded-full px-2 py-0.5 font-medium truncate max-w-[140px]"
                style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
              >
                {folderLabel}
              </span>
            ) : (
              <span />
            )}
            {onMoveToFolder && (
              <select
                aria-label={`Move ${latest.title} to folder`}
                data-testid={`doc-move-select-${latest.id}`}
                value={latest.folder_id ?? ''}
                onChange={(e) => onMoveToFolder(latest.id, e.target.value || null)}
                className="rounded-md border px-2 py-0.5 text-[11px] max-w-[150px]"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--text-secondary)',
                }}
              >
                <option value="">Move: My Vault (Root)</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    Move: {f.name}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}

        {/* Collapsible Tax Packet Sub-Documents & Insights Drawer */}
        {taxPacket && (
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
              onClick={() => setTaxDrawerOpen((v) => !v)}
              className="w-full flex items-center justify-between gap-2 px-3 py-2 text-xs font-semibold cursor-pointer"
              style={{ color: 'var(--text-primary)' }}
            >
              <span>
                Sub-Documents &amp; Insights ({taxPacket.sub_documents.length} forms · Tax{' '}
                {taxPacket.tax_year ?? latest.document_date.slice(0, 4)})
              </span>
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform ${taxDrawerOpen ? 'rotate-180' : ''}`}
              />
            </button>
            {taxDrawerOpen && (
              <div
                data-testid={`tax-packet-drawer-${latest.id}`}
                className="p-3 pt-1 space-y-3 border-t"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <TaxPacketInsightsList
                  documentId={latest.id}
                  insights={taxPacket.insights}
                />
                <TaxSubDocumentsList
                  documentId={latest.id}
                  subDocuments={taxPacket.sub_documents}
                  compact
                />
              </div>
            )}
          </div>
        )}

        {/* Dated Version History */}
        {versionsOpen && versions.length > 1 && (
          <div
            className="rounded-xl border p-2.5 space-y-1.5 text-xs"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
              Versions ({versions.length})
            </div>
            {versions.map((v) => (
              <div key={v.id} className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onPreview(v.id)}
                  className="text-left hover:underline cursor-pointer truncate"
                >
                  <strong>v{v.version_number}</strong> · {v.document_date} · {v.filename}
                </button>
                {v.owner_user_id === currentUserId && (
                  <button
                    type="button"
                    onClick={() => onDelete(v.id)}
                    className="text-[11px] underline cursor-pointer shrink-0"
                    style={{ color: 'var(--status-error)' }}
                  >
                    Delete
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Simplified Notes Drawer (hidden by default) */}
        {noteOpen && (
          <div
            data-testid={`note-drawer-${latest.id}`}
            className="rounded-xl border p-2.5 space-y-2"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            {latest.notes.map((n) => (
              <div
                key={n.id}
                className="flex items-center justify-between gap-2 text-xs"
              >
                <div className="min-w-0 flex items-center gap-1.5">
                  {n.directive_tag !== 'general' && (
                    <span
                      className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold shrink-0"
                      style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                    >
                      {DIRECTIVE_LABELS[n.directive_tag]}
                    </span>
                  )}
                  <span className="truncate">{n.note_text}</span>
                </div>
                {(n.author_user_id === currentUserId || latest.owner_user_id === currentUserId) && (
                  <button
                    type="button"
                    aria-label="Delete note"
                    onClick={() => onDeleteNote(latest.id, n.id)}
                    className="p-1 cursor-pointer shrink-0"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                )}
              </div>
            ))}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                submitNote();
              }}
              className="flex items-center gap-1.5"
            >
              <input
                type="text"
                aria-label={`Add note for ${latest.title}`}
                placeholder="Add a note…"
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
                className="flex-1 min-w-0 rounded-lg border px-2.5 py-1 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--text-primary)',
                }}
              />
              <Button
                type="submit"
                variant="secondary"
                size="sm"
                disabled={!noteDraft.trim()}
                loading={addNotePending}
                data-testid={`save-note-${latest.id}`}
              >
                Save
              </Button>
            </form>
          </div>
        )}

        {/* Minimal Action Bar */}
        <div
          className="mt-auto pt-2 border-t flex items-center justify-between gap-1.5"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              data-testid={`preview-doc-${latest.id}`}
              onClick={() => onPreview(latest.id)}
              className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--brand-primary)' }}
            >
              <Eye className="h-3.5 w-3.5" />
              <span>Open</span>
            </button>
            <button
              type="button"
              data-testid={`toggle-note-${latest.id}`}
              aria-expanded={noteOpen}
              onClick={() => setNoteOpen((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
              style={{
                borderColor: noteOpen ? 'var(--brand-primary)' : 'var(--border-subtle)',
                backgroundColor: noteOpen ? 'var(--brand-subtle)' : 'transparent',
                color: noteOpen ? 'var(--brand-primary)' : 'var(--text-secondary)',
              }}
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              <span>{latest.notes.length > 0 ? `Notes (${latest.notes.length})` : 'Note'}</span>
            </button>
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              data-testid={`reanalyze-doc-${latest.id}`}
              aria-label="Re-analyze"
              title="Re-analyze"
              disabled={reanalyzePending}
              onClick={() => onReanalyze(latest.id)}
              className="p-1.5 rounded-lg border cursor-pointer"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
            >
              <RefreshCw className={`h-3.5 w-3.5 ${reanalyzePending ? 'animate-spin' : ''}`} />
            </button>
            {versions.length > 1 && (
              <button
                type="button"
                aria-label={`Version history (${versions.length})`}
                onClick={() => setVersionsOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                <History className="h-3.5 w-3.5" />
                <span>v{versions.length}</span>
              </button>
            )}
            {latest.owner_user_id === currentUserId && (
              <button
                type="button"
                aria-label={`Delete ${latest.title}`}
                onClick={() => onDelete(latest.id)}
                className="p-1.5 rounded-lg border cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--status-error)' }}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </article>
  );
}
