import { AlertTriangle, CheckCircle2, Clock, FileText, RefreshCw, XCircle } from 'lucide-react';
import type { SyncHealth } from '../../types/api';
import { formatRelativeTime } from '../../lib/money';

interface SyncHealthBadgeProps {
  health: SyncHealth;
  lastSyncedAt: string | null;
  isStale?: boolean;
  onReconnect?: () => void;
}

export function SyncHealthBadge({ health, lastSyncedAt, isStale, onReconnect }: SyncHealthBadgeProps) {
  const rel = formatRelativeTime(lastSyncedAt);

  if (health === 'mfa_required') {
    return (
      <button
        type="button"
        onClick={onReconnect}
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium cursor-pointer transition-colors"
        style={{
          backgroundColor: 'var(--status-stale-bg)',
          color: 'var(--status-stale)',
        }}
      >
        <AlertTriangle className="h-3.5 w-3.5" />
        <span>Reconnect</span>
      </button>
    );
  }

  if (health === 'syncing') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--status-pending-bg)',
          color: 'var(--status-pending)',
        }}
      >
        <RefreshCw className="h-3 w-3 animate-spin" />
        <span>Syncing…</span>
      </span>
    );
  }

  if (health === 'error') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--status-error-bg)',
          color: 'var(--status-error)',
        }}
      >
        <XCircle className="h-3 w-3" />
        <span>Sync Error</span>
      </span>
    );
  }

  if (health === 'stale' || Boolean(isStale)) {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--status-stale-bg)',
          color: 'var(--status-stale)',
        }}
      >
        <Clock className="h-3 w-3" />
        <span>{health === 'manual' ? `Manual · Stale · ${rel}` : `Stale · ${rel}`}</span>
      </span>
    );
  }

  if (health === 'manual') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--bg-surface-subtle)',
          color: 'var(--text-secondary)',
        }}
      >
        <FileText className="h-3 w-3" />
        <span>Manual · {rel}</span>
      </span>
    );
  }

  if (health === 'aging') {
    return (
      <span
        className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
        style={{
          backgroundColor: 'var(--bg-surface-subtle)',
          color: 'var(--text-secondary)',
        }}
      >
        <Clock className="h-3 w-3" />
        <span>{rel}</span>
      </span>
    );
  }

  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium"
      style={{
        backgroundColor: 'var(--status-fresh-bg)',
        color: 'var(--status-fresh)',
      }}
    >
      <CheckCircle2 className="h-3 w-3" />
      <span>Synced {rel}</span>
    </span>
  );
}
