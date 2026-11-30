import type { QueryClient } from '@tanstack/react-query';
import { isBrowserDemoMode } from './demo-mode';

export type SseConnectionState = 'connected' | 'reconnecting' | 'polling';

let activeSource: EventSource | null = null;
let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
let attemptCount = 0;

const pendingKeys = new Set<string>();

function scheduleInvalidate(queryClient: QueryClient, keys: string[]): void {
  for (const k of keys) pendingKeys.add(k);
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => {
    const toFlush = [...pendingKeys];
    pendingKeys.clear();
    for (const k of toFlush) {
      void queryClient.invalidateQueries({ queryKey: [k] });
    }
  }, 300);
}

const SSE_INVALIDATIONS: [string, string[]][] = [
  ['sync.account.updated', ['accounts', 'connections', 'net-worth', 'transactions']],
  ['sync.completed', ['accounts', 'connections', 'net-worth', 'portfolio', 'transactions', 'cashflow', 'budgets', 'system']],
  ['sync_completed', ['accounts', 'connections', 'net-worth', 'portfolio', 'transactions', 'cashflow', 'budgets', 'system']],
  ['quotes.updated', ['portfolio', 'net-worth', 'system']],
  ['quotes_updated', ['portfolio', 'net-worth', 'system']],
  ['net_worth_updated', ['net-worth', 'accounts', 'portfolio']],
  ['connection.needs_reauth', ['connections', 'events']],
  ['reauth_needed', ['connections', 'events']],
  ['connection.consent_expiring_soon', ['connections', 'events']],
  ['inbox.updated', ['inbox', 'system']],
  ['inbox_file_detected', ['inbox', 'system']],
  ['vault_updated', ['documents', 'tax', 'cashflow', 'portfolio', 'forecast', 'pending-actions', 'net-worth', 'transactions']],
];

export function startSyncStream(
  queryClient: QueryClient,
  onStateChange: (state: SseConnectionState) => void,
): () => void {
  if (isBrowserDemoMode()) {
    onStateChange('connected');
    return () => {};
  }

  let stopped = false;

  const connect = () => {
    if (stopped || typeof EventSource === 'undefined') return;
    activeSource?.close();

    const source = new EventSource('/api/v1/events/sync-stream', { withCredentials: true });
    activeSource = source;

    source.onopen = () => {
      attemptCount = 0;
      onStateChange('connected');
    };

    for (const [eventName, keys] of SSE_INVALIDATIONS) {
      source.addEventListener(eventName, () => scheduleInvalidate(queryClient, keys));
    }

    source.onerror = () => {
      source.close();
      if (stopped) return;
      attemptCount += 1;
      if (attemptCount > 5) {
        onStateChange('polling');
        return;
      }
      onStateChange('reconnecting');
      const delayMs = Math.min(30_000, 1000 * 2 ** (attemptCount - 1));
      reconnectTimer = setTimeout(connect, delayMs);
    };
  };

  connect();

  return () => {
    stopped = true;
    if (debounceTimer) clearTimeout(debounceTimer);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    activeSource?.close();
    activeSource = null;
  };
}

export function stopSyncStream(): void {
  if (debounceTimer) clearTimeout(debounceTimer);
  if (reconnectTimer) clearTimeout(reconnectTimer);
  activeSource?.close();
  activeSource = null;
}
