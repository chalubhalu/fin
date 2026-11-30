import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FolderSync, Inbox, RefreshCw, Settings2, Trash2 } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  InboxConfigSchema,
  InboxPendingResponseSchema,
  StatementCommitResponseSchema,
  StatementScanPreviewResponseSchema,
  type AccountDTO,
  type InboxPendingItem,
  type StatementScanPreviewResponse,
} from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { TextInput } from '../../components/ui/TextInput';
import { formatRelativeTime } from '../../lib/money';

export function WatchFolderInbox({ accounts }: { accounts: AccountDTO[] }) {
  const queryClient = useQueryClient();
  const [editingDir, setEditingDir] = useState(false);
  const [dirInput, setDirInput] = useState('');
  const [enabledInput, setEnabledInput] = useState(true);
  const [selectedAcctByItem, setSelectedAcctByItem] = useState<Record<string, string>>({});
  const [droppedFile, setDroppedFile] = useState<File | null>(null);
  const [dropPreview, setDropPreview] = useState<StatementScanPreviewResponse | null>(null);
  const [dropAccountId, setDropAccountId] = useState('');
  const [scanningDrop, setScanningDrop] = useState(false);
  const [committingDrop, setCommittingDrop] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const configQuery = useQuery({
    queryKey: ['inbox', 'config'],
    queryFn: () => apiRequest('/api/v1/inbox/config', { schema: InboxConfigSchema }),
  });

  const pendingQuery = useQuery({
    queryKey: ['inbox', 'pending'],
    queryFn: () => apiRequest('/api/v1/inbox/pending', { schema: InboxPendingResponseSchema }),
  });

  const invalidateInbox = () => {
    void queryClient.invalidateQueries({ queryKey: ['inbox'] });
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
  };

  const scanInbox = useMutation({
    mutationFn: () => apiRequest('/api/v1/inbox/scan', { method: 'POST' }),
    onSuccess: () => {
      setError(null);
      invalidateInbox();
      setStatusMsg('Scanned watch folder for new statements.');
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Scan failed.'),
  });

  const saveConfig = useMutation({
    mutationFn: (body: { enabled: boolean; watch_dir: string }) =>
      apiRequest('/api/v1/inbox/config', { method: 'PUT', body, schema: InboxConfigSchema }),
    onSuccess: () => {
      setError(null);
      setEditingDir(false);
      invalidateInbox();
      setStatusMsg('Watch-folder settings saved.');
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save folder.'),
  });

  const commitItem = useMutation({
    mutationFn: async ({ item, accountId }: { item: InboxPendingItem; accountId: string }) => {
      const res = await apiRequest('/api/v1/statements/commit', {
        method: 'POST',
        body: { preview_token: item.preview_token, account_id: accountId },
        schema: StatementCommitResponseSchema,
      });
      await apiRequest(`/api/v1/inbox/pending/${item.id}`, { method: 'DELETE' });
      return res;
    },
    onSuccess: (res) => {
      setError(null);
      invalidateInbox();
      setStatusMsg(
        `Committed ${res.inserted_txns} transaction(s) & ${res.updated_holdings} holding(s).`,
      );
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Commit failed.'),
  });

  const dismissItem = useMutation({
    mutationFn: (itemId: string) =>
      apiRequest(`/api/v1/inbox/pending/${itemId}`, { method: 'DELETE' }),
    onSuccess: () => {
      setError(null);
      invalidateInbox();
    },
  });

  const cfg = configQuery.data;
  const items = pendingQuery.data?.items ?? [];

  const handleOpenEdit = () => {
    setDirInput(cfg?.watch_dir ?? '~/FinInbox');
    setEnabledInput(cfg?.enabled ?? true);
    setEditingDir((v) => !v);
    setError(null);
  };

  const handleSaveConfig = (e: FormEvent) => {
    e.preventDefault();
    saveConfig.mutate({ enabled: enabledInput, watch_dir: dirInput.trim() || '~/FinInbox' });
  };

  const handleDropScan = async (file: File | null) => {
    setDroppedFile(file);
    setDropPreview(null);
    setError(null);
    setStatusMsg(null);
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    if (accounts[0]?.id) fd.append('account_id', dropAccountId || accounts[0].id);
    setScanningDrop(true);
    try {
      const res = await apiRequest('/api/v1/statements/scan-preview', {
        method: 'POST',
        formData: fd,
        schema: StatementScanPreviewResponseSchema,
      });
      setDropPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to scan dropped statement.');
    } finally {
      setScanningDrop(false);
    }
  };

  const handleCommitDrop = async () => {
    if (!dropPreview) return;
    const targetId = dropAccountId || accounts[0]?.id;
    if (!targetId) {
      setError('Create or select a target account first.');
      return;
    }
    setCommittingDrop(true);
    setError(null);
    try {
      const res = await apiRequest('/api/v1/statements/commit', {
        method: 'POST',
        body: { preview_token: dropPreview.preview_token, account_id: targetId },
        schema: StatementCommitResponseSchema,
      });
      setDropPreview(null);
      setDroppedFile(null);
      invalidateInbox();
      setStatusMsg(
        `Committed ${res.inserted_txns} transaction(s) & ${res.updated_holdings} holding(s).`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to commit statement.');
    } finally {
      setCommittingDrop(false);
    }
  };

  return (
    <section
      data-testid="watch-folder-inbox"
      className="rounded-[14px] border p-4 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <FolderSync className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <div className="text-sm font-semibold">Statement Watch-Folder Inbox</div>
            <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Drop PDF/CSV/OFX statements into{' '}
              <code className="font-mono text-[11px]">{cfg?.watch_dir ?? '~/FinInbox'}</code>
              {cfg?.last_scanned_at ? ` · Scanned ${formatRelativeTime(cfg.last_scanned_at)}` : ''}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" variant="secondary" size="sm" onClick={handleOpenEdit}>
            <Settings2 className="h-3.5 w-3.5" />
            <span>Folder</span>
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            loading={scanInbox.isPending}
            onClick={() => scanInbox.mutate()}
            data-testid="inbox-scan-now-btn"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Scan Now</span>
          </Button>
        </div>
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

      {editingDir && (
        <form
          onSubmit={handleSaveConfig}
          className="rounded-xl border p-3 flex flex-wrap items-end gap-3"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div className="flex-1 min-w-[200px]">
            <TextInput
              label="Watch Folder Path"
              value={dirInput}
              onChange={(e) => setDirInput(e.target.value)}
              placeholder="~/FinInbox"
            />
          </div>
          <label className="inline-flex items-center gap-1.5 text-xs pb-2 cursor-pointer">
            <input
              type="checkbox"
              checked={enabledInput}
              onChange={(e) => setEnabledInput(e.target.checked)}
            />
            <span>Auto-scan enabled</span>
          </label>
          <Button type="submit" variant="primary" size="sm" loading={saveConfig.isPending}>
            Save
          </Button>
        </form>
      )}

      <FileDropzone
        accept=".pdf,.csv,.xlsx,.ofx,.qfx"
        selectedFile={droppedFile}
        disabled={scanningDrop}
        testId="accounts-statement-dropzone"
        label={
          scanningDrop
            ? 'Scanning dropped statement...'
            : 'Drag & drop any Bank, Credit Card, or Portfolio PDF / CSV / XLSX / OFX statement here'
        }
        hint="Instant local scan & preview before committing to an account (max 10 MB)"
        onFileSelect={(file) => void handleDropScan(file)}
      />

      {dropPreview && (
        <div
          data-testid="accounts-drop-preview"
          className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div>
            <div className="font-semibold">
              {dropPreview.filename} ·{' '}
              <span className="uppercase">{dropPreview.statement_kind.replace('_', ' ')}</span>
              {dropPreview.detected_institution ? ` (${dropPreview.detected_institution})` : ''}
            </div>
            <div style={{ color: 'var(--text-secondary)' }}>
              {dropPreview.diagnostics.extracted_tx_count} txn(s) ·{' '}
              {dropPreview.diagnostics.extracted_holding_count} holding(s)
              {dropPreview.ending_balance_minor != null && (
                <>
                  {' '}
                  · Balance <SensitiveValue kind="money" amountMinor={dropPreview.ending_balance_minor} />
                </>
              )}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label="Target account for dropped statement"
              value={dropAccountId || accounts[0]?.id || ''}
              onChange={(e) => setDropAccountId(e.target.value)}
              className="rounded-lg border px-2 py-1.5 text-xs text-slate-900 dark:text-slate-100"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
            <Button
              type="button"
              variant="primary"
              size="sm"
              loading={committingDrop}
              disabled={!accounts.length}
              onClick={() => void handleCommitDrop()}
            >
              Commit
            </Button>
          </div>
        </div>
      )}

      {items.length > 0 ? (
        <div className="space-y-2">
          {items.map((item) => {
            const targetAcctId = selectedAcctByItem[item.id] || accounts[0]?.id || '';
            return (
              <div
                key={item.id}
                data-testid={`inbox-item-${item.filename}`}
                className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Inbox className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                    <span className="font-semibold truncate">{item.filename}</span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium uppercase"
                      style={{
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {item.statement_kind.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-2" style={{ color: 'var(--text-secondary)' }}>
                    {item.detected_institution && (
                      <span className="capitalize">{item.detected_institution}</span>
                    )}
                    <span>· {item.extracted_tx_count} txn(s)</span>
                    <span>· {item.extracted_holding_count} holding(s)</span>
                    {item.ending_balance_minor != null && (
                      <span>
                        · Balance <SensitiveValue kind="money" amountMinor={item.ending_balance_minor} />
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <select
                    aria-label={`Target account for ${item.filename}`}
                    value={targetAcctId}
                    onChange={(e) =>
                      setSelectedAcctByItem((prev) => ({ ...prev, [item.id]: e.target.value }))
                    }
                    className="rounded-lg border px-2 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    {accounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    disabled={!targetAcctId}
                    loading={commitItem.isPending}
                    onClick={() => commitItem.mutate({ item, accountId: targetAcctId })}
                  >
                    Commit
                  </Button>
                  <button
                    type="button"
                    aria-label={`Dismiss ${item.filename}`}
                    onClick={() => dismissItem.mutate(item.id)}
                    className="p-1.5 rounded-lg border cursor-pointer"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
          No pending statements in inbox. Drop a file in your watch folder and click Scan Now.
        </div>
      )}
    </section>
  );
}
