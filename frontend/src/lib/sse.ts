import type { QueryClient } from '@tanstack/react-query';
import { isBrowserDemoMode } from './demo-api';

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

    source.addEventListener('sync.account.updated', () =>
      scheduleInvalidate(queryClient, ['accounts', 'connections', 'net-worth', 'transactions']),
    );
    source.addEventListener('sync.completed', () =>
      scheduleInvalidate(queryClient, ['accounts', 'connections', 'net-worth', 'portfolio', 'transactions', 'cashflow', 'budgets']),
    );
    source.addEventListener('quotes.updated', () =>
      scheduleInvalidate(queryClient, ['portfolio', 'net-worth']),
    );
    source.addEventListener('connection.needs_reauth', () =>
      scheduleInvalidate(queryClient, ['connections', 'events']),
    );
    source.addEventListener('connection.consent_expiring_soon', () =>
      scheduleInvalidate(queryClient, ['connections', 'events']),
    );
    source.addEventListener('inbox.updated', () =>
      scheduleInvalidate(queryClient, ['inbox']),
    );
    source.addEventListener('vault_updated', () =>
      scheduleInvalidate(queryClient, ['documents', 'tax', 'cashflow', 'portfolio', 'forecast', 'pending-actions', 'net-worth', 'transactions']),
    );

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
