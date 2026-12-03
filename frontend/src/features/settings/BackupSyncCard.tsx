import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Download, FolderSync, ShieldCheck, XCircle } from 'lucide-react';
import { apiDownloadBlob, apiRequest, ApiError } from '../../lib/api-client';
import {
  BackupVerifyResponseSchema,
  VaultBackupCreateResponseSchema,
  VaultBackupsResponseSchema,
  VaultBackupVerifyResponseSchema,
  type BackupVerifyResponse,
  type VaultBackupVerifyResponse,
} from '../../types/api';
import { FileDropzone } from '../../components/ui/FileDropzone';

function formatTimestampShort(iso: string | null | undefined): string {
  if (!iso) return 'Not yet run';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function BackupSyncCard() {
  const queryClient = useQueryClient();
  const [downloadingBackup, setDownloadingBackup] = useState(false);
  const [verifyingBackup, setVerifyingBackup] = useState(false);
  const [verifyResult, setVerifyResult] = useState<BackupVerifyResponse | null>(null);
  const [backupError, setBackupError] = useState<string | null>(null);

  const [backupDirInput, setBackupDirInput] = useState('');
  const [syncBackupStatus, setSyncBackupStatus] = useState<string | null>(null);
  const [syncBackupError, setSyncBackupError] = useState<string | null>(null);
  const [verifyByPath, setVerifyByPath] = useState<Record<string, VaultBackupVerifyResponse>>({});

  const backupsQuery = useQuery({
    queryKey: ['system', 'backups'],
    queryFn: () =>
      apiRequest('/api/v1/system/backups', {
        schema: VaultBackupsResponseSchema,
      }),
  });

  useEffect(() => {
    if (backupsQuery.data?.backup_dir !== undefined) {
      setBackupDirInput(backupsQuery.data.backup_dir);
    }
  }, [backupsQuery.data?.backup_dir]);

  const saveBackupDirMutation = useMutation({
    mutationFn: (backupDir: string) =>
      apiRequest('/api/v1/system/backups/settings', {
        method: 'PUT',
        body: { backup_dir: backupDir },
        schema: VaultBackupsResponseSchema,
      }),
    onSuccess: (res) => {
      queryClient.setQueryData(['system', 'backups'], res);
      setSyncBackupError(null);
      setSyncBackupStatus('Backup sync folder saved.');
    },
    onError: (err) => {
      setSyncBackupStatus(null);
      setSyncBackupError(err instanceof ApiError ? err.message : 'Failed to update backup folder.');
    },
  });

  const createBackupMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/backups', {
        method: 'POST',
        schema: VaultBackupCreateResponseSchema,
      }),
    onSuccess: () => {
      setSyncBackupError(null);
      setSyncBackupStatus('Encrypted vault backup created.');
      void queryClient.invalidateQueries({ queryKey: ['system', 'backups'] });
    },
    onError: (err) => {
      setSyncBackupStatus(null);
      setSyncBackupError(
        err instanceof ApiError ? err.message : 'Failed to create encrypted backup.',
      );
    },
  });

  const verifyBackupPathMutation = useMutation({
    mutationFn: (path: string) =>
      apiRequest('/api/v1/system/backups/verify', {
        method: 'POST',
        body: { path },
        schema: VaultBackupVerifyResponseSchema,
      }),
    onSuccess: (res, path) => {
      setSyncBackupError(null);
      setVerifyByPath((prev) => ({ ...prev, [path]: res }));
    },
    onError: (err, path) => {
      setVerifyByPath((prev) => ({
        ...prev,
        [path]: {
          valid: false,
          path,
          db_sha256: '',
          error: err instanceof ApiError ? err.message : 'Integrity verification failed.',
        },
      }));
    },
  });

  const handleDownloadBackup = async () => {
    setBackupError(null);
    setDownloadingBackup(true);
    try {
      const { blob, filename } = await apiDownloadBlob('/api/v1/vault/backup', 'POST');
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setBackupError(err instanceof ApiError ? err.message : 'Failed to export encrypted backup.');
    } finally {
      setDownloadingBackup(false);
    }
  };

  const handleVerifyBackup = async (file: File | null) => {
    if (!file) return;
    setBackupError(null);
    setVerifyResult(null);
    if (file.size > 50 * 1024 * 1024) {
      setBackupError('Backup file exceeds 50 MB limit.');
      return;
    }
    setVerifyingBackup(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiRequest('/api/v1/vault/backup/verify', {
        method: 'POST',
        formData: fd,
        schema: BackupVerifyResponseSchema,
      });
      setVerifyResult(res);
    } catch (err) {
      setBackupError(
        err instanceof ApiError ? err.message : 'Backup integrity verification failed.',
      );
    } finally {
      setVerifyingBackup(false);
    }
  };

  return (
    <>
      {/* Encrypted Backup & Integrity Verify (SEC-34) */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4" style={{ color: 'var(--status-fresh)' }} />
          <h2 className="text-[15px] font-semibold">Encrypted Backup &amp; Restore Verify</h2>
        </div>
        <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Exports an AES-256-GCM encrypted <code>.finbackup</code> bundle containing your SQLCipher
          database, key envelope, and SHA-256 manifest. Verify backups anytime without altering live
          data.
        </p>

        {backupError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {backupError}
          </div>
        )}

        {verifyResult && (
          <div
            data-testid="backup-verify-result"
            className="rounded-lg px-3 py-2 text-xs space-y-1"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <CheckCircle2 className="h-4 w-4" />
              <span>Backup Valid ({verifyResult.format_version})</span>
            </div>
            <div>
              Size: {verifyResult.db_size_bytes.toLocaleString()} bytes · SHA-256:{' '}
              <span className="font-mono-ticker">{verifyResult.db_sha256.slice(0, 16)}…</span>
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            data-testid="download-backup-btn"
            disabled={downloadingBackup}
            onClick={() => void handleDownloadBackup()}
            className="inline-flex items-center gap-1.5 rounded-[10px] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <Download className="h-3.5 w-3.5" />
            <span>{downloadingBackup ? 'Exporting…' : 'Download Encrypted Backup'}</span>
          </button>

          <div className="flex-1 min-w-[260px]">
            <FileDropzone
              accept=".finbackup"
              selectedFile={null}
              disabled={verifyingBackup}
              testId="backup-verify-dropzone"
              label={
                verifyingBackup
                  ? 'Verifying .finbackup...'
                  : 'Drag & drop .finbackup file to verify integrity, or click to browse'
              }
              onFileSelect={(file) => void handleVerifyBackup(file)}
            />
          </div>
        </div>
      </section>

      {/* Encrypted Vault Backup & Sync Folder (iCloud / Syncthing) (v3.0.0) */}
      <section
        data-testid="vault-backup-card"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FolderSync className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h2 className="text-[15px] font-semibold">
                Encrypted Vault Backup &amp; Sync Folder (iCloud / Syncthing)
              </h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Writes encrypted SQLCipher snapshots + wrapped key envelope (never plaintext or raw
                DEK) to your local sync folder
              </p>
            </div>
          </div>

          <button
            type="button"
            data-testid="create-backup-btn"
            disabled={createBackupMutation.isPending}
            onClick={() => createBackupMutation.mutate()}
            className="inline-flex items-center gap-1.5 rounded-[10px] px-3.5 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>{createBackupMutation.isPending ? 'Creating…' : 'Create Encrypted Backup'}</span>
          </button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveBackupDirMutation.mutate(backupDirInput.trim());
          }}
          className="flex flex-wrap items-end gap-2"
        >
          <div className="flex-1 min-w-[240px]">
            <label
              htmlFor="backup-sync-folder-input"
              className="block text-xs font-medium mb-1"
              style={{ color: 'var(--text-secondary)' }}
            >
              Backup Sync Folder Path
            </label>
            <input
              id="backup-sync-folder-input"
              data-testid="backup-dir-input"
              type="text"
              value={backupDirInput}
              onChange={(e) => setBackupDirInput(e.target.value)}
              placeholder="~/Library/Mobile Documents/com~apple~CloudDocs/FinBackups"
              className="w-full rounded-[10px] border px-3 py-2 text-xs font-mono-ticker"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
                color: 'var(--text-primary)',
              }}
            />
          </div>
          <button
            type="submit"
            data-testid="save-backup-dir-btn"
            disabled={saveBackupDirMutation.isPending}
            className="rounded-[10px] border px-3.5 py-2 text-xs font-semibold cursor-pointer disabled:opacity-60"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface-subtle)',
              color: 'var(--text-primary)',
            }}
          >
            {saveBackupDirMutation.isPending ? 'Saving…' : 'Save Folder'}
          </button>
        </form>

        {syncBackupError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {syncBackupError}
          </div>
        )}
        {syncBackupStatus && (
          <div
            data-testid="vault-backup-status"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            {syncBackupStatus}
          </div>
        )}

        <div className="space-y-2" data-testid="backup-history-list">
          <div
            className="text-[11px] font-semibold uppercase tracking-wider"
            style={{ color: 'var(--text-muted)' }}
          >
            Backup History ({backupsQuery.data?.backups.length ?? 0})
          </div>

          {(backupsQuery.data?.backups.length ?? 0) === 0 ? (
            <div
              className="rounded-xl border px-3 py-3 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-muted)',
              }}
            >
              No encrypted backups created in this folder yet.
            </div>
          ) : (
            <div className="space-y-2">
              {backupsQuery.data!.backups.map((b, idx) => {
                const v = verifyByPath[b.path];
                return (
                  <div
                    key={b.path}
                    data-testid="backup-history-row"
                    className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-2 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="font-semibold truncate">{b.filename}</div>
                      <div
                        className="text-[11px] tabular-nums"
                        style={{ color: 'var(--text-muted)' }}
                      >
                        {formatTimestampShort(b.created_at)} · {b.size_bytes.toLocaleString()} B ·
                        SHA-256:{' '}
                        <span className="font-mono-ticker">
                          {b.db_sha256 ? `${b.db_sha256.slice(0, 12)}…` : '—'}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {v && (
                        <span
                          data-testid={`backup-verify-pill-${idx}`}
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: v.valid
                              ? 'var(--status-fresh-bg)'
                              : 'var(--status-error-bg)',
                            color: v.valid ? 'var(--status-fresh)' : 'var(--status-error)',
                          }}
                        >
                          {v.valid ? (
                            <>
                              <CheckCircle2 className="h-3 w-3" />
                              <span>Verified Encrypted</span>
                            </>
                          ) : (
                            <>
                              <XCircle className="h-3 w-3" />
                              <span>{v.error ?? 'Integrity Failed'}</span>
                            </>
                          )}
                        </span>
                      )}
                      <button
                        type="button"
                        data-testid={`verify-backup-btn-${idx}`}
                        disabled={verifyBackupPathMutation.isPending}
                        onClick={() => verifyBackupPathMutation.mutate(b.path)}
                        className="rounded-lg border px-2.5 py-1 text-[11px] font-semibold cursor-pointer"
                        style={{
                          borderColor: 'var(--border-strong)',
                          backgroundColor: 'var(--bg-surface)',
                          color: 'var(--text-primary)',
                        }}
                      >
                        Verify Integrity
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </section>
    </>
  );
}
