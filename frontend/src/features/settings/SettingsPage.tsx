import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  FolderSync,
  Globe,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  WifiOff,
  XCircle,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, ApiError } from '../../lib/api-client';
import {
  BackupVerifyResponseSchema,
  DeploymentStatusResponseSchema,
  FinanceAuditResponseSchema,
  HouseholdTaxDefaultsPatchResponseSchema,
  LlmSettingsResponseSchema,
  LlmTestResponseSchema,
  PrivacyEgressResponseSchema,
  SchedulerStatusResponseSchema,
  TaxJurisdictionsResponseSchema,
  VaultBackupCreateResponseSchema,
  VaultBackupsResponseSchema,
  VaultBackupVerifyResponseSchema,
  type AuthMeResponse,
  type BackupVerifyResponse,
  type FinanceAuditResponse,
  type LlmTestResponse,
  type VaultBackupVerifyResponse,
} from '../../types/api';
import { DEFAULT_FILING_STATUSES, DEFAULT_US_STATES } from '../../lib/tax-jurisdictions';
import { useUiStore } from '../../stores/ui-store';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

const AUDIT_PILLARS: { key: string; label: string }[] = [
  { key: 'net_worth', label: 'Net Worth' },
  { key: 'portfolio', label: 'Portfolio' },
  { key: 'cashflow', label: 'Cashflow' },
  { key: 'goals', label: 'Goals' },
];

function getAuditStatusStyle(status: string): { bg: string; color: string; label: string } {
  if (status === 'pass') {
    return { bg: 'var(--status-fresh-bg)', color: 'var(--status-fresh)', label: 'PASS' };
  }
  if (status === 'warn') {
    return { bg: 'var(--status-stale-bg)', color: 'var(--status-stale)', label: 'WARN' };
  }
  return { bg: 'var(--status-error-bg)', color: 'var(--status-error)', label: 'FAIL' };
}

export function SettingsPage({
  session,
  onLockVault,
}: {
  session: AuthMeResponse;
  onLockVault: () => void;
}) {
  const theme = useUiStore((s) => s.theme);
  const setTheme = useUiStore((s) => s.setTheme);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const setPrivacyMode = useUiStore((s) => s.setPrivacyMode);
  const strictPrivacyCharts = useUiStore((s) => s.strictPrivacyCharts);
  const setStrictPrivacyCharts = useUiStore((s) => s.setStrictPrivacyCharts);
  const idleTimeoutMinutes = useUiStore((s) => s.idleTimeoutMinutes);
  const setIdleTimeoutMinutes = useUiStore((s) => s.setIdleTimeoutMinutes);
  const scope = useUiStore((s) => s.scope);

  const queryClient = useQueryClient();
  const [downloadingBackup, setDownloadingBackup] = useState(false);
  const [verifyingBackup, setVerifyingBackup] = useState(false);
  const [verifyResult, setVerifyResult] = useState<BackupVerifyResponse | null>(null);
  const [backupError, setBackupError] = useState<string | null>(null);
  const [runningAudit, setRunningAudit] = useState(false);
  const [auditResult, setAuditResult] = useState<FinanceAuditResponse | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);

  const [backupDirInput, setBackupDirInput] = useState('');
  const [syncBackupStatus, setSyncBackupStatus] = useState<string | null>(null);
  const [syncBackupError, setSyncBackupError] = useState<string | null>(null);
  const [verifyByPath, setVerifyByPath] = useState<Record<string, VaultBackupVerifyResponse>>({});

  // Household Tax Defaults (50 States + DC + All Filers)
  const [defaultFilingStatus, setDefaultFilingStatus] = useState(
    session.household.default_filing_status ?? 'mfj',
  );
  const [defaultTaxState, setDefaultTaxState] = useState(
    session.household.default_tax_state ?? 'CA',
  );
  const [taxDefaultsStatus, setTaxDefaultsStatus] = useState<string | null>(null);
  const [taxDefaultsError, setTaxDefaultsError] = useState<string | null>(null);

  // Local AI / LLM Engine (Gemma 3 Default)
  const [llmProvider, setLlmProvider] = useState('disabled');
  const [llmBaseUrl, setLlmBaseUrl] = useState('http://127.0.0.1:11434');
  const [llmModel, setLlmModel] = useState('gemma3:4b');
  const [llmStatusMsg, setLlmStatusMsg] = useState<string | null>(null);
  const [llmErrorMsg, setLlmErrorMsg] = useState<string | null>(null);
  const [llmTestResult, setLlmTestResult] = useState<LlmTestResponse | null>(null);

  const jurisdictionsQuery = useQuery({
    queryKey: ['tax', 'jurisdictions'],
    queryFn: () =>
      apiRequest('/api/v1/tax/jurisdictions', { schema: TaxJurisdictionsResponseSchema }),
    retry: false,
  });

  const llmQuery = useQuery({
    queryKey: ['system', 'llm'],
    queryFn: () =>
      apiRequest('/api/v1/system/llm', { schema: LlmSettingsResponseSchema }),
    retry: false,
  });

  useEffect(() => {
    const d = llmQuery.data;
    if (!d) return;
    if (d.provider) setLlmProvider(d.provider);
    if (d.base_url) setLlmBaseUrl(d.base_url);
    if (d.model) setLlmModel(d.model);
  }, [llmQuery.data]);

  const saveTaxDefaultsMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/household/tax-defaults', {
        method: 'PATCH',
        body: {
          default_filing_status: defaultFilingStatus,
          default_tax_state: defaultTaxState,
          sync_active_year: true,
        },
        schema: HouseholdTaxDefaultsPatchResponseSchema,
      }),
    onSuccess: () => {
      setTaxDefaultsError(null);
      setTaxDefaultsStatus('Vault tax defaults updated.');
      void queryClient.invalidateQueries({ queryKey: ['tax'] });
      void queryClient.invalidateQueries({ queryKey: ['household'] });
      void queryClient.invalidateQueries({ queryKey: ['auth'] });
      void queryClient.invalidateQueries({ queryKey: ['advisor'] });
    },
    onError: (err) => {
      setTaxDefaultsStatus(null);
      setTaxDefaultsError(err instanceof ApiError ? err.message : 'Failed to update tax defaults.');
    },
  });

  const saveLlmMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm', {
        method: 'PUT',
        body: {
          provider: llmProvider,
          base_url: llmBaseUrl,
          model: llmModel || 'gemma3:4b',
        },
        schema: LlmSettingsResponseSchema,
      }),
    onSuccess: (res) => {
      queryClient.setQueryData(['system', 'llm'], res);
      setLlmErrorMsg(null);
      setLlmStatusMsg(`Local AI settings saved (${res.provider === 'disabled' ? 'BM25 Only' : `${res.provider} · ${res.model}`}).`);
    },
    onError: (err) => {
      setLlmStatusMsg(null);
      setLlmErrorMsg(err instanceof ApiError ? err.message : 'Failed to update Local AI settings.');
    },
  });

  const testLlmMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/test', {
        method: 'POST',
        body: {
          provider: llmProvider === 'disabled' ? 'ollama' : llmProvider,
          base_url: llmBaseUrl,
          model: llmModel || 'gemma3:4b',
        },
        schema: LlmTestResponseSchema,
      }),
    onSuccess: (res) => {
      setLlmTestResult(res);
      setLlmErrorMsg(res.reachable ? null : res.error ?? 'Local LLM server did not respond.');
    },
    onError: (err) => {
      setLlmTestResult(null);
      setLlmErrorMsg(err instanceof ApiError ? err.message : 'Failed to test local LLM endpoint.');
    },
  });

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
      setSyncBackupError(err instanceof ApiError ? err.message : 'Failed to create encrypted backup.');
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

  const deploymentQuery = useQuery({
    queryKey: ['system', 'deployment-status'],
    queryFn: () =>
      apiRequest('/api/v1/system/deployment-status', {
        schema: DeploymentStatusResponseSchema,
      }),
  });

  const egressQuery = useQuery({
    queryKey: ['system', 'privacy-egress'],
    queryFn: () =>
      apiRequest('/api/v1/system/privacy-egress', {
        schema: PrivacyEgressResponseSchema,
      }),
  });

  const schedulerQuery = useQuery({
    queryKey: ['system', 'scheduler-status'],
    queryFn: () =>
      apiRequest('/api/v1/system/scheduler-status', {
        schema: SchedulerStatusResponseSchema,
      }),
  });

  const toggleOfflineMutation = useMutation({
    mutationFn: (strictOfflineMode: boolean) =>
      apiRequest('/api/v1/system/privacy-egress', {
        method: 'PUT',
        body: { strict_offline_mode: strictOfflineMode },
        schema: PrivacyEgressResponseSchema,
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(['system', 'privacy-egress'], updated);
      void queryClient.invalidateQueries({ queryKey: ['system', 'scheduler-status'] });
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

  const handleRunAudit = async () => {
    setAuditError(null);
    setRunningAudit(true);
    try {
      const res = await apiRequest(`/api/v1/system/finance-audit?scope=${scope}`, {
        schema: FinanceAuditResponseSchema,
      });
      setAuditResult(res);
    } catch (err) {
      setAuditError(err instanceof ApiError ? err.message : 'Failed to run finance system audit.');
    } finally {
      setRunningAudit(false);
    }
  };

  const dep = deploymentQuery.data;
  const modeLabel =
    dep?.deployment_mode === 'remote'
      ? dep.remote_proxy === 'cloudflare_access'
        ? 'Remote · Cloudflare Access'
        : dep.remote_proxy === 'render'
          ? 'Remote · Render HTTPS'
          : 'Remote · Tailscale HTTPS'
      : 'Local Loopback (127.0.0.1)';

  const egressData = egressQuery.data;
  const strictOffline = egressData?.strict_offline_mode ?? false;
  const egressLogs =
    egressData?.recent_requests ??
    egressData?.entries ??
    egressData?.events ??
    egressData?.requests ??
    [];
  const schedulerData = schedulerQuery.data;
  const daemonState =
    schedulerData?.state ??
    schedulerData?.status ??
    (schedulerData?.active ? 'active' : 'paused_locked');
  const lastQuoteSync = schedulerData?.last_quote_sync_at ?? schedulerData?.last_quote_sync ?? null;
  const lastPlaidSync = schedulerData?.last_plaid_sync_at ?? schedulerData?.last_plaid_sync ?? null;
  const watchedInboxPath =
    schedulerData?.watched_inbox_path ?? schedulerData?.inbox_watch_dir ?? '~/FinInbox';

  const formatTimestampShort = (iso: string | null | undefined): string => {
    if (!iso) return 'Not yet run';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  };

  return (
    <div className="max-w-2xl space-y-5">
      {/* Remote Access & Tailscale Status (v0.5) */}
      <section
        className="rounded-[14px] border p-5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Globe className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <h2 className="text-[15px] font-semibold">Remote Access &amp; Tailscale Status</h2>
          </div>
          <span
            data-testid="deployment-mode-badge"
            className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
            style={{
              backgroundColor: dep?.tls_active ? 'var(--status-fresh-bg)' : 'var(--bg-surface-subtle)',
              color: dep?.tls_active ? 'var(--status-fresh)' : 'var(--text-secondary)',
            }}
          >
            {modeLabel}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Public Origin</div>
            <div className="font-medium mt-0.5 truncate">
              {dep?.public_origin ?? 'Loopback Only (http://127.0.0.1:8420)'}
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Transport &amp; Version</div>
            <div className="font-medium mt-0.5">
              {dep?.tls_active ? 'HTTPS / TLS Active' : 'Localhost HTTP'} · v{dep?.version ?? '0.5.0'}
            </div>
          </div>
        </div>
      </section>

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
          database, key envelope, and SHA-256 manifest. Verify backups anytime without altering live data.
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
                Writes encrypted SQLCipher snapshots + wrapped key envelope (never plaintext or raw DEK) to your local sync folder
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
                      <div className="text-[11px] tabular-nums" style={{ color: 'var(--text-muted)' }}>
                        {formatTimestampShort(b.created_at)} · {b.size_bytes.toLocaleString()} B · SHA-256:{' '}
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

      {/* Vault & Session Security */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <h2 className="text-[15px] font-semibold">Vault &amp; Session Security</h2>
        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Active session: <strong>{session.user.email}</strong>
        </div>

        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium">Idle Auto-Lock Timeout</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Automatically clears memory cache and locks vault after inactivity
            </div>
          </div>
          <select
            value={idleTimeoutMinutes}
            onChange={(e) => setIdleTimeoutMinutes(Number(e.target.value))}
            className="rounded-lg border px-3 py-1.5 text-sm"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          >
            <option value={5}>5 minutes</option>
            <option value={15}>15 minutes (Default)</option>
            <option value={30}>30 minutes</option>
            <option value={60}>60 minutes</option>
          </select>
        </div>

        <div className="pt-2">
          <button
            type="button"
            onClick={onLockVault}
            className="rounded-[10px] border px-4 py-2 text-xs font-semibold cursor-pointer"
            style={{
              borderColor: 'var(--status-error)',
              color: 'var(--status-error)',
            }}
          >
            Lock Vault Now (⌘⇧L)
          </button>
        </div>
      </section>

      {/* Household Tax Jurisdiction Defaults */}
      <section
        data-testid="household-tax-defaults-card"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center gap-2">
          <Scale className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
          <div>
            <h2 className="text-[15px] font-semibold">Vault Tax Profile Defaults</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Applies to tax estimation, Advisor recommendations, and quarterly calendar deadlines across all 50 US states &amp; non-US profiles
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Default Filing Status</label>
            <select
              aria-label="Default Filing Status"
              data-testid="settings-filing-status-select"
              value={defaultFilingStatus}
              onChange={(e) => setDefaultFilingStatus(e.target.value)}
              className="w-full rounded-lg border px-3 py-1.5 text-sm"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              {(jurisdictionsQuery.data?.filing_statuses ?? DEFAULT_FILING_STATUSES).map((fs) => (
                <option key={fs.code} value={fs.code}>
                  {fs.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Default State / Jurisdiction</label>
            <select
              aria-label="Default Tax State"
              data-testid="settings-tax-state-select"
              value={defaultTaxState}
              onChange={(e) => setDefaultTaxState(e.target.value)}
              className="w-full rounded-lg border px-3 py-1.5 text-sm"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              {(jurisdictionsQuery.data?.states ?? DEFAULT_US_STATES).map((st) => (
                <option key={st.code} value={st.code}>
                  {st.code === 'NONE' ? st.name : `${st.name} (${st.code})`}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs">
            {taxDefaultsError && <span style={{ color: 'var(--status-error)' }}>{taxDefaultsError}</span>}
            {taxDefaultsStatus && <span style={{ color: 'var(--status-fresh)' }}>{taxDefaultsStatus}</span>}
          </div>
          <button
            type="button"
            data-testid="save-tax-defaults-btn"
            disabled={saveTaxDefaultsMutation.isPending}
            onClick={() => saveTaxDefaultsMutation.mutate()}
            className="rounded-lg px-3.5 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            {saveTaxDefaultsMutation.isPending ? 'Saving…' : 'Save Tax Defaults'}
          </button>
        </div>
      </section>

      {/* Local AI / LLM Engine (Gemma 3 Default) */}
      <section
        data-testid="local-llm-settings-card"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h2 className="text-[15px] font-semibold">Local AI / LLM Engine</h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Optional loopback-only model for Document Q&amp;A synthesis (defaults to Gemma 3 4B)
              </p>
            </div>
          </div>
          <span
            className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
            style={{
              backgroundColor:
                llmProvider === 'disabled' ? 'var(--bg-surface-subtle)' : 'var(--status-fresh-bg)',
              color:
                llmProvider === 'disabled' ? 'var(--text-secondary)' : 'var(--status-fresh)',
            }}
          >
            {llmProvider === 'disabled' ? 'BM25 Retrieval Only' : `${llmProvider} · ${llmModel}`}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium mb-1">Provider Mode</label>
            <select
              aria-label="Local LLM Provider"
              data-testid="llm-provider-select"
              value={llmProvider}
              onChange={(e) => {
                const next = e.target.value;
                setLlmProvider(next);
                if (next === 'openai_compat' && llmBaseUrl.includes('11434')) {
                  setLlmBaseUrl('http://127.0.0.1:1234/v1');
                } else if (next === 'ollama' && llmBaseUrl.includes('1234')) {
                  setLlmBaseUrl('http://127.0.0.1:11434');
                }
              }}
              className="w-full rounded-lg border px-3 py-1.5 text-sm"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              <option value="disabled">Disabled (BM25 Excerpts Only)</option>
              <option value="ollama">Ollama (Local · Recommended)</option>
              <option value="openai_compat">OpenAI-Compatible Local (LM Studio / llama.cpp / MLX)</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium mb-1">Model Identifier</label>
            <input
              type="text"
              aria-label="Local LLM Model"
              data-testid="llm-model-input"
              value={llmModel}
              onChange={(e) => setLlmModel(e.target.value)}
              placeholder="gemma3:4b"
              className="w-full rounded-lg border px-3 py-1.5 text-sm font-mono"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span style={{ color: 'var(--text-muted)' }}>Recommended:</span>
          {(llmQuery.data?.recommended_models?.length
            ? llmQuery.data.recommended_models
            : [
                { id: 'gemma3:4b', label: 'Gemma 3 4B' },
                { id: 'gemma3:12b', label: 'Gemma 3 12B' },
                { id: 'qwen2.5:7b', label: 'Qwen 2.5 7B' },
                { id: 'llama3.2:3b', label: 'Llama 3.2 3B' },
              ]
          ).map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => setLlmModel(m.id)}
              className="rounded-full border px-2 py-0.5 cursor-pointer"
              style={{
                borderColor: llmModel === m.id ? 'var(--brand-primary)' : 'var(--border-subtle)',
                color: llmModel === m.id ? 'var(--brand-primary)' : 'var(--text-secondary)',
                backgroundColor: llmModel === m.id ? 'var(--brand-subtle)' : 'var(--bg-surface)',
              }}
            >
              {m.id}
            </button>
          ))}
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">
            Loopback Endpoint URL (127.0.0.1 / localhost only)
          </label>
          <input
            type="text"
            aria-label="Local LLM Base URL"
            data-testid="llm-base-url-input"
            value={llmBaseUrl}
            onChange={(e) => setLlmBaseUrl(e.target.value)}
            placeholder="http://127.0.0.1:11434"
            className="w-full rounded-lg border px-3 py-1.5 text-xs font-mono"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          />
        </div>

        {llmTestResult && (
          <div
            data-testid="llm-test-result"
            className="rounded-lg border px-3 py-2 text-xs space-y-1"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: llmTestResult.reachable
                ? 'var(--status-fresh-bg)'
                : 'var(--status-stale-bg)',
            }}
          >
            <div className="font-semibold">
              {llmTestResult.reachable
                ? `Connected to ${llmTestResult.provider} (${llmTestResult.installed_models.length} local model${llmTestResult.installed_models.length === 1 ? '' : 's'} detected)`
                : 'Local LLM server unreachable'}
            </div>
            {llmTestResult.installed_models.length > 0 && (
              <div style={{ color: 'var(--text-secondary)' }}>
                Installed: {llmTestResult.installed_models.join(', ')}
              </div>
            )}
            {llmTestResult.install_hint && (
              <div className="font-mono text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                Setup hint: {llmTestResult.install_hint}
              </div>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs">
            {llmErrorMsg && <span style={{ color: 'var(--status-error)' }}>{llmErrorMsg}</span>}
            {llmStatusMsg && <span style={{ color: 'var(--status-fresh)' }}>{llmStatusMsg}</span>}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="test-llm-btn"
              disabled={testLlmMutation.isPending}
              onClick={() => testLlmMutation.mutate()}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-60"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
            >
              {testLlmMutation.isPending ? 'Testing…' : 'Test & Discover Models'}
            </button>
            <button
              type="button"
              data-testid="save-llm-btn"
              disabled={saveLlmMutation.isPending}
              onClick={() => saveLlmMutation.mutate()}
              className="rounded-lg px-3.5 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              {saveLlmMutation.isPending ? 'Saving…' : 'Save Local AI'}
            </button>
          </div>
        </div>
      </section>

      {/* Privacy & Appearance */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <h2 className="text-[15px] font-semibold">Privacy &amp; Appearance</h2>

        <label className="flex items-center justify-between cursor-pointer">
          <div>
            <div className="text-sm font-medium">Privacy Mode (⌘⇧P / Shift+P)</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Redacts dollar amounts and account masks from DOM text nodes
            </div>
          </div>
          <input
            type="checkbox"
            checked={privacyMode}
            onChange={(e) => setPrivacyMode(e.target.checked)}
          />
        </label>

        <label className="flex items-center justify-between cursor-pointer">
          <div>
            <div className="text-sm font-medium">Strict Privacy Mode on Charts</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Additionally blurs chart curves while Privacy Mode is active
            </div>
          </div>
          <input
            type="checkbox"
            checked={strictPrivacyCharts}
            onChange={(e) => setStrictPrivacyCharts(e.target.checked)}
          />
        </label>

        <div className="flex items-center justify-between">
          <div className="text-sm font-medium">Theme</div>
          <div className="inline-flex gap-2 text-xs">
            <button
              type="button"
              onClick={() => setTheme('light')}
              className="rounded-lg border px-3 py-1.5 font-medium cursor-pointer"
              style={{
                borderColor: theme === 'light' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              Light
            </button>
            <button
              type="button"
              onClick={() => setTheme('dark')}
              className="rounded-lg border px-3 py-1.5 font-medium cursor-pointer"
              style={{
                borderColor: theme === 'dark' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              Dark
            </button>
          </div>
        </div>
      </section>

      {/* Privacy & Network Egress Monitor (v2.29.0) */}
      <section
        data-testid="privacy-egress-card"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {strictOffline ? (
              <WifiOff className="h-4 w-4" style={{ color: 'var(--status-stale)' }} />
            ) : (
              <ShieldCheck className="h-4 w-4" style={{ color: 'var(--status-fresh)' }} />
            )}
            <div>
              <h2 className="text-[15px] font-semibold">Privacy &amp; Network Egress Monitor</h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Audits every outbound connection against a strict domain allowlist
              </p>
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
            <input
              type="checkbox"
              data-testid="strict-offline-toggle"
              aria-label="Strict Offline Mode"
              checked={strictOffline}
              disabled={toggleOfflineMutation.isPending}
              onChange={(e) => toggleOfflineMutation.mutate(e.target.checked)}
            />
            <span>Strict Offline Mode</span>
          </label>
        </div>

        {(egressData?.allowlist?.length ?? 0) > 0 && (
          <div className="space-y-1.5">
            <div
              className="text-[11px] font-semibold uppercase tracking-wider"
              style={{ color: 'var(--text-muted)' }}
            >
              Allowed Domains
            </div>
            <div className="flex flex-wrap gap-1.5" data-testid="egress-allowlist">
              {egressData!.allowlist.map((domain) => (
                <span
                  key={domain}
                  className="rounded-full border px-2 py-0.5 text-[11px] font-mono-ticker"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-secondary)',
                  }}
                >
                  {domain}
                </span>
              ))}
            </div>
          </div>
        )}

        <div className="space-y-2">
          <div className="flex items-center justify-between text-[11px]" style={{ color: 'var(--text-muted)' }}>
            <span className="font-semibold uppercase tracking-wider">Recent Outbound Requests</span>
            <span className="tabular-nums">
              {egressLogs.length} logged · {egressData?.blocked_count ?? egressLogs.filter((l) => !l.allowed).length} blocked
            </span>
          </div>

          {egressLogs.length === 0 ? (
            <div
              className="rounded-xl border px-3 py-3 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-muted)',
              }}
            >
              No external outbound requests recorded yet in this session.
            </div>
          ) : (
            <div
              className="overflow-x-auto rounded-xl border"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <table className="w-full text-left text-xs" data-testid="egress-log-table">
                <thead style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-muted)' }}>
                  <tr>
                    <th className="px-3 py-2 font-semibold">Provider / Host</th>
                    <th className="px-3 py-2 font-semibold">Method</th>
                    <th className="px-3 py-2 font-semibold">Status</th>
                    <th className="px-3 py-2 font-semibold text-right">Bytes</th>
                  </tr>
                </thead>
                <tbody className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                  {egressLogs.slice(0, 12).map((entry, idx) => (
                    <tr key={`${entry.timestamp}-${entry.host}-${idx}`} data-testid="egress-log-row">
                      <td className="px-3 py-2">
                        <div className="font-medium">{entry.host}</div>
                        <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                          {entry.provider} · {formatTimestampShort(entry.timestamp)}
                        </div>
                      </td>
                      <td className="px-3 py-2 font-mono-ticker text-[11px]">{entry.method}</td>
                      <td className="px-3 py-2">
                        <span
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: entry.allowed
                              ? 'var(--status-fresh-bg)'
                              : 'var(--status-error-bg)',
                            color: entry.allowed ? 'var(--status-fresh)' : 'var(--status-error)',
                          }}
                        >
                          {entry.allowed ? (
                            <>
                              <CheckCircle2 className="h-3 w-3" />
                              <span>{entry.status_code ?? 'Allowed'}</span>
                            </>
                          ) : (
                            <>
                              <ShieldAlert className="h-3 w-3" />
                              <span>{entry.blocked_reason ?? 'Blocked'}</span>
                            </>
                          )}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                        {entry.bytes_received.toLocaleString()} B
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {/* Autonomous Background Daemon (v2.29.0) */}
      <section
        data-testid="autonomous-daemon-card"
        className="rounded-[14px] border p-5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h2 className="text-[15px] font-semibold">Autonomous Background Daemon</h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Runs only while your local vault is unlocked; auto-pauses immediately on lock
              </p>
            </div>
          </div>

          <span
            data-testid="daemon-state-badge"
            className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
            style={{
              backgroundColor:
                daemonState === 'active' ? 'var(--status-fresh-bg)' : 'var(--status-stale-bg)',
              color: daemonState === 'active' ? 'var(--status-fresh)' : 'var(--status-stale)',
            }}
          >
            {daemonState === 'active'
              ? 'Active'
              : daemonState === 'disabled'
                ? 'Disabled'
                : 'Paused (Locked)'}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div
            className="rounded-xl border p-3 space-y-1"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="font-semibold">Market-Hours Quotes</div>
            <div style={{ color: 'var(--text-secondary)' }}>
              Every {schedulerData?.quote_interval_seconds ?? 60}s (Mon–Fri ET)
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              Last: {formatTimestampShort(lastQuoteSync)}
            </div>
          </div>

          <div
            className="rounded-xl border p-3 space-y-1"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="font-semibold">Scheduled Plaid Sync</div>
            <div style={{ color: 'var(--text-secondary)' }}>
              Incremental 4–6h (7d 2FA cooldown)
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              Last: {formatTimestampShort(lastPlaidSync)}
            </div>
          </div>

          <div
            className="rounded-xl border p-3 space-y-1"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="font-semibold">~/FinInbox Watchdog</div>
            <div className="font-mono-ticker truncate" style={{ color: 'var(--text-secondary)' }}>
              {watchedInboxPath}
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              {schedulerData?.watchdog_active === false ? 'Watcher idle' : 'Watching .pdf/.xlsx/.csv/.ofx'}
            </div>
          </div>
        </div>
      </section>

      {/* First-Principles Finance System Audit (v2.24.0) */}
      <section
        data-testid="finance-audit-card"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h2 className="text-[15px] font-semibold">First-Principles Finance System Audit</h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Verifies 12 accounting identities &amp; cross-surface invariants across Net Worth, Portfolio, Cashflow, and Goals
              </p>
            </div>
          </div>

          <button
            type="button"
            data-testid="run-finance-audit-btn"
            disabled={runningAudit}
            onClick={() => void handleRunAudit()}
            className="inline-flex items-center gap-1.5 rounded-[10px] px-4 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <Activity className={`h-3.5 w-3.5 ${runningAudit ? 'animate-pulse' : ''}`} />
            <span>{runningAudit ? 'Running Audit…' : 'Run Finance Audit'}</span>
          </button>
        </div>

        {auditError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {auditError}
          </div>
        )}

        {auditResult && (
          <div className="space-y-4">
            <div
              data-testid="finance-audit-summary"
              className="rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="flex items-center gap-2 flex-wrap">
                <span
                  data-testid="finance-audit-overall-status"
                  className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                  style={{
                    backgroundColor: getAuditStatusStyle(auditResult.overall_status).bg,
                    color: getAuditStatusStyle(auditResult.overall_status).color,
                  }}
                >
                  {getAuditStatusStyle(auditResult.overall_status).label}
                </span>
                <span className="font-semibold tabular-nums" data-testid="finance-audit-score">
                  {auditResult.score_pct}%
                </span>
                {auditResult.month && (
                  <span style={{ color: 'var(--text-muted)' }}>· {auditResult.month}</span>
                )}
              </div>
              <div className="tabular-nums font-medium" style={{ color: 'var(--text-secondary)' }}>
                {auditResult.passed_count} passed / {auditResult.warn_count} warn / {auditResult.fail_count} fail
              </div>
            </div>

            <div className="space-y-3">
              {AUDIT_PILLARS.map((pillar) => {
                const pillarChecks = auditResult.checks.filter((c) => c.pillar === pillar.key);
                if (pillarChecks.length === 0) return null;
                return (
                  <div key={pillar.key} className="space-y-1.5">
                    <div
                      className="text-[11px] font-semibold uppercase tracking-wider"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      {pillar.label}
                    </div>
                    <div className="space-y-1.5">
                      {pillarChecks.map((c) => {
                        const st = getAuditStatusStyle(c.status);
                        return (
                          <div
                            key={c.id}
                            data-testid={`finance-audit-check-${c.id}`}
                            className="rounded-xl border p-3 text-xs space-y-1"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              backgroundColor: 'var(--bg-surface-subtle)',
                            }}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="flex items-center gap-1.5 font-semibold min-w-0">
                                {c.status === 'pass' ? (
                                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: st.color }} />
                                ) : c.status === 'warn' ? (
                                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" style={{ color: st.color }} />
                                ) : (
                                  <XCircle className="h-3.5 w-3.5 shrink-0" style={{ color: st.color }} />
                                )}
                                <span className="truncate">{c.title}</span>
                              </div>
                              <span
                                className="rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0"
                                style={{ backgroundColor: st.bg, color: st.color }}
                              >
                                {st.label}
                              </span>
                            </div>
                            {c.detail && (
                              <div style={{ color: 'var(--text-secondary)' }}>{c.detail}</div>
                            )}
                            {(c.expected_minor != null || c.actual_minor != null) && (
                              <div className="tabular-nums text-[11px]" style={{ color: 'var(--text-muted)' }}>
                                {c.expected_minor != null && (
                                  <>
                                    Expected:{' '}
                                    <SensitiveValue kind="money" amountMinor={c.expected_minor} showCents={false} />
                                  </>
                                )}
                                {c.expected_minor != null && c.actual_minor != null && ' · '}
                                {c.actual_minor != null && (
                                  <>
                                    Actual:{' '}
                                    <SensitiveValue kind="money" amountMinor={c.actual_minor} showCents={false} />
                                  </>
                                )}
                              </div>
                            )}
                            {c.remediation && (
                              <div className="text-[11px] font-medium" style={{ color: 'var(--brand-primary)' }}>
                                Remediation: {c.remediation}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
