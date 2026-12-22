import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Cpu, ShieldAlert, ShieldCheck, WifiOff } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { PrivacyEgressResponseSchema, SchedulerStatusResponseSchema } from '../../types/api';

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

export function PrivacyEgressCard() {
  const queryClient = useQueryClient();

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

  return (
    <>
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
          <div
            className="flex items-center justify-between text-[11px]"
            style={{ color: 'var(--text-muted)' }}
          >
            <span className="font-semibold uppercase tracking-wider">Recent Outbound Requests</span>
            <span className="tabular-nums">
              {egressLogs.length} logged ·{' '}
              {egressData?.blocked_count ?? egressLogs.filter((l) => !l.allowed).length} blocked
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
                <thead
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-muted)',
                  }}
                >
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
                      <td
                        className="px-3 py-2 text-right tabular-nums"
                        style={{ color: 'var(--text-secondary)' }}
                      >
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
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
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
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="font-semibold">Scheduled Plaid Sync</div>
            <div style={{ color: 'var(--text-secondary)' }}>
              {schedulerData?.plaid_interval_minutes != null
                ? schedulerData.plaid_interval_minutes >= 60
                  ? `Every ${Math.round(schedulerData.plaid_interval_minutes / 60)}h (7d 2FA cooldown)`
                  : `Every ${schedulerData.plaid_interval_minutes}m (7d 2FA cooldown)`
                : 'Incremental 4–6h (7d 2FA cooldown)'}
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              Last: {formatTimestampShort(lastPlaidSync)}
            </div>
          </div>

          <div
            className="rounded-xl border p-3 space-y-1"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="font-semibold">~/FinInbox Watchdog</div>
            <div className="font-mono-ticker truncate" style={{ color: 'var(--text-secondary)' }}>
              {watchedInboxPath}
            </div>
            <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
              {schedulerData?.watchdog_active === false
                ? 'Watcher idle'
                : 'Watching .pdf/.xlsx/.csv/.ofx'}
            </div>
          </div>
        </div>
      </section>
    </>
  );
}
