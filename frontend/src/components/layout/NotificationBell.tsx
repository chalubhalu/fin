import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell, BellOff, Check, RotateCcw, X } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { useUiStore } from '../../stores/ui-store';
import {
  LlmRestartResponseSchema,
  NotificationDismissAllResponseSchema,
  NotificationDismissResponseSchema,
  NotificationRestoreResponseSchema,
  NotificationsResponseSchema,
  type NotificationItem,
} from '../../types/api';
import type { NavRoute } from './AppShell';

const ROUTE_MAP: Record<string, NavRoute> = {
  overview: 'overview',
  accounts: 'accounts',
  portfolio: 'portfolio',
  transactions: 'transactions',
  cashflow: 'cashflow',
  tax: 'tax',
  forecast: 'forecast',
  calendar: 'calendar',
  strategies: 'strategies',
  credit: 'credit',
  checklist: 'checklist',
  documents: 'documents',
  advisor: 'advisor',
  household: 'household',
  settings: 'settings',
};

function resolveRoute(raw: string | null | undefined): NavRoute {
  const cleaned = (raw ?? '').replace(/^\/+/, '').split('?')[0]?.toLowerCase() ?? '';
  return ROUTE_MAP[cleaned] ?? 'accounts';
}

export function NotificationBell({
  onNavigate,
  onNavigateDeepLink,
}: {
  onNavigate: (route: NavRoute) => void;
  onNavigateDeepLink?: ((target: string) => void) | undefined;
}) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<'active' | 'snoozed'>('active');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const notifQuery = useQuery({
    queryKey: ['notifications', scope],
    queryFn: () =>
      apiRequest(`/api/v1/notifications?scope=${scope}&include_snoozed=true`, {
        schema: NotificationsResponseSchema,
      }),
    refetchInterval: 60_000,
    retry: false,
  });

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    const onMouseDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onMouseDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onMouseDown);
    };
  }, [open]);

  const dismissMutation = useMutation({
    mutationFn: ({
      item,
      mode,
    }: {
      item: NotificationItem;
      mode: 'smart' | 'snooze_7d' | 'mute';
    }) =>
      apiRequest(`/api/v1/notifications/${encodeURIComponent(item.key)}/dismiss`, {
        method: 'POST',
        body: {
          mode,
          fingerprint: item.fingerprint,
          category: item.category,
        },
        schema: NotificationDismissResponseSchema,
      }),
    onSuccess: (res) => {
      setStatusMsg(res.message);
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  const restoreMutation = useMutation({
    mutationFn: (key: string) =>
      apiRequest(`/api/v1/notifications/${encodeURIComponent(key)}/restore`, {
        method: 'POST',
        schema: NotificationRestoreResponseSchema,
      }),
    onSuccess: () => {
      setStatusMsg('Notification restored to Active.');
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  const dismissAllMutation = useMutation({
    mutationFn: (keys: string[]) =>
      apiRequest('/api/v1/notifications/dismiss-all', {
        method: 'POST',
        body: { keys },
        schema: NotificationDismissAllResponseSchema,
      }),
    onSuccess: (res) => {
      setStatusMsg(`Snoozed ${res.dismissed} notification${res.dismissed === 1 ? '' : 's'}.`);
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  const restartLlmMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/system/llm/restart', {
        method: 'POST',
        schema: LlmRestartResponseSchema,
      }),
    onSuccess: (res) => {
      setStatusMsg(res.message);
      void queryClient.invalidateQueries({ queryKey: ['notifications'] });
    },
  });

  const data = notifQuery.data;
  const allItems = data?.notifications ?? [];
  const activeItems = allItems.filter((n) => n.state === 'active');
  const snoozedItems = allItems.filter((n) => n.state === 'snoozed' || n.state === 'muted');
  const unreadCount = data?.unread_count ?? activeItems.length;
  const shownItems = tab === 'active' ? activeItems : snoozedItems;

  const handleCta = (item: NotificationItem) => {
    if (item.cta_action === 'restart_ollama') {
      restartLlmMutation.mutate();
      return;
    }
    setOpen(false);
    if (onNavigateDeepLink && item.cta_route) {
      onNavigateDeepLink(item.cta_route);
    } else {
      onNavigate(resolveRoute(item.cta_route));
    }
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        data-testid="notifications-bell-btn"
        aria-label="Notifications"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="relative inline-flex items-center justify-center min-h-[44px] min-w-[44px] sm:min-h-0 sm:min-w-0 p-2 rounded-lg border cursor-pointer transition-colors"
        style={{
          borderColor: 'var(--border-subtle)',
          backgroundColor: open ? 'var(--brand-subtle)' : 'transparent',
          color: open ? 'var(--brand-primary)' : 'var(--text-secondary)',
        }}
      >
        <Bell className="h-4 w-4" />
        {unreadCount > 0 && (
          <span
            data-testid="notifications-unread-badge"
            className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full text-[10px] font-bold text-white flex items-center justify-center tabular-nums"
            style={{ backgroundColor: 'var(--status-error)' }}
          >
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <>
          <div
            data-testid="notifications-backdrop"
            onClick={() => setOpen(false)}
            className="fixed inset-0 bg-black/30 z-40 sm:hidden"
            aria-hidden="true"
          />
          <div
            data-testid="notifications-popover"
            role="dialog"
            aria-label="Notifications Center"
            className="fixed inset-x-3 top-[4.25rem] max-h-[calc(100dvh-6rem)] flex flex-col sm:absolute sm:inset-x-auto sm:top-auto sm:right-0 sm:mt-2 sm:w-[380px] sm:max-h-[480px] rounded-2xl border shadow-xl z-50 overflow-hidden"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
          <div
            className="px-4 py-3 border-b flex items-center justify-between gap-2"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="flex items-center gap-2 text-xs font-semibold">
              <span>Notifications</span>
              {data?.cap_limit != null && activeItems.length >= data.cap_limit && (
                <span className="text-[10px] font-normal" style={{ color: 'var(--text-muted)' }}>
                  (Top {data.cap_limit})
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              {tab === 'active' && activeItems.length > 0 && (
                <button
                  type="button"
                  data-testid="notifications-dismiss-all-btn"
                  disabled={dismissAllMutation.isPending}
                  onClick={() => dismissAllMutation.mutate(activeItems.map((i) => i.key))}
                  className="text-[11px] font-medium hover:underline cursor-pointer"
                  style={{ color: 'var(--brand-primary)' }}
                >
                  Dismiss all
                </button>
              )}
              <button
                type="button"
                aria-label="Close notifications"
                onClick={() => setOpen(false)}
                className="inline-flex items-center justify-center min-h-[36px] min-w-[36px] sm:min-h-0 sm:min-w-0 p-1 rounded cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* Active / Snoozed & Muted Tabs */}
          <div
            className="px-4 pt-2 flex items-center gap-3 border-b text-xs"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <button
              type="button"
              data-testid="notifications-tab-active"
              onClick={() => setTab('active')}
              className="pb-2 font-semibold border-b-2 cursor-pointer transition-colors"
              style={{
                borderColor: tab === 'active' ? 'var(--brand-primary)' : 'transparent',
                color: tab === 'active' ? 'var(--brand-primary)' : 'var(--text-muted)',
              }}
            >
              Active ({activeItems.length})
            </button>
            <button
              type="button"
              data-testid="notifications-tab-snoozed"
              onClick={() => setTab('snoozed')}
              className="pb-2 font-semibold border-b-2 cursor-pointer transition-colors"
              style={{
                borderColor: tab === 'snoozed' ? 'var(--brand-primary)' : 'transparent',
                color: tab === 'snoozed' ? 'var(--brand-primary)' : 'var(--text-muted)',
              }}
            >
              Snoozed &amp; Muted ({snoozedItems.length})
            </button>
          </div>

          {statusMsg && (
            <div
              data-testid="notifications-status-msg"
              className="px-4 py-2 text-[11px] border-b flex items-center justify-between gap-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              <span>{statusMsg}</span>
              <button
                type="button"
                onClick={() => setStatusMsg(null)}
                className="underline cursor-pointer"
              >
                Hide
              </button>
            </div>
          )}

          <div className="flex-1 min-h-0 overflow-y-auto divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
            {shownItems.length === 0 ? (
              <div className="p-6 text-center text-xs space-y-1.5" style={{ color: 'var(--text-muted)' }}>
                <Check className="h-5 w-5 mx-auto" style={{ color: 'var(--fin-gain)' }} />
                <div>
                  {tab === 'active'
                    ? 'All caught up — no active alerts.'
                    : 'No snoozed or muted notifications.'}
                </div>
              </div>
            ) : (
              shownItems.map((item) => {
                const dotColor =
                  item.severity === 'high'
                    ? 'var(--status-error)'
                    : item.severity === 'medium'
                      ? 'var(--status-stale)'
                      : 'var(--text-muted)';
                return (
                  <div
                    key={item.key}
                    data-testid={`notification-item-${item.key}`}
                    className="p-3.5 space-y-2 text-xs"
                  >
                    <div className="flex items-start gap-2">
                      <span
                        className="mt-1.5 h-2 w-2 rounded-full shrink-0"
                        style={{ backgroundColor: dotColor }}
                      />
                      <div className="flex-1 min-w-0 space-y-0.5 break-words">
                        <div className="font-semibold leading-snug break-words">{item.title}</div>
                        <p className="text-[11px] leading-relaxed break-words" style={{ color: 'var(--text-secondary)' }}>
                          {item.detail}
                        </p>
                        {item.recurrence_hint && (
                          <div className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                            {item.recurrence_hint}
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pl-4">
                      <div className="flex items-center gap-1.5">
                        {item.cta_label && (
                          <button
                            type="button"
                            data-testid={`notification-cta-${item.key}`}
                            onClick={() => handleCta(item)}
                            className="rounded-lg px-2.5 py-1 text-[11px] font-semibold text-white cursor-pointer"
                            style={{ backgroundColor: 'var(--brand-primary)' }}
                          >
                            {item.cta_label}
                          </button>
                        )}
                      </div>

                      <div className="flex items-center gap-1.5">
                        {item.state === 'active' ? (
                          <>
                            <button
                              type="button"
                              data-testid={`notification-dismiss-${item.key}`}
                              disabled={dismissMutation.isPending}
                              onClick={() => dismissMutation.mutate({ item, mode: 'smart' })}
                              className="rounded-lg border px-2 py-1 text-[11px] font-medium cursor-pointer"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              Dismiss
                            </button>
                            <button
                              type="button"
                              data-testid={`notification-mute-${item.key}`}
                              aria-label={`Mute ${item.title}`}
                              disabled={dismissMutation.isPending}
                              onClick={() => dismissMutation.mutate({ item, mode: 'mute' })}
                              className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium cursor-pointer"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                color: 'var(--text-muted)',
                              }}
                            >
                              <BellOff className="h-3 w-3" />
                              <span>Mute</span>
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            data-testid={`notification-restore-${item.key}`}
                            disabled={restoreMutation.isPending}
                            onClick={() => restoreMutation.mutate(item.key)}
                            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              color: 'var(--brand-primary)',
                            }}
                          >
                            <RotateCcw className="h-3 w-3" />
                            <span>Restore</span>
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
        </>
      )}
    </div>
  );
}
