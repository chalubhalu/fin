import { lazy, startTransition, Suspense, useCallback, useEffect, useRef, useState, type ComponentType } from 'react';
import { keepPreviousData, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { apiRequest, clearInMemoryCsrfToken, setOnUnauthorized } from './lib/api-client';
import {
  disableBrowserDemoMode,
  enableBrowserDemoMode,
  isBrowserDemoMode,
  isDemoModeLocked,
} from './lib/demo-api';
import { prefetchRouteData } from './lib/route-prefetch';
import { startSyncStream, stopSyncStream, type SseConnectionState } from './lib/sse';
import {
  AuthMeResponseSchema,
  HealthResponseSchema,
  type AuthMeResponse,
  type HealthResponse,
} from './types/api';
import { useUiStore } from './stores/ui-store';
import { VaultGate } from './features/vault/VaultGate';
import { AppShell, type NavRoute } from './components/layout/AppShell';
import { ErrorBoundary, isChunkLoadError } from './components/ui/ErrorBoundary';
import { OverviewPage } from './features/overview/OverviewPage';
import { QuickAddModal } from './features/connections/QuickAddModal';

const loadAccountsPage = () =>
  import('./features/accounts/AccountsPage').then((m) => ({ default: m.AccountsPage }));
const loadPortfolioPage = () =>
  import('./features/portfolio/PortfolioPage').then((m) => ({ default: m.PortfolioPage }));
const loadTransactionsPage = () =>
  import('./features/transactions/TransactionsPage').then((m) => ({ default: m.TransactionsPage }));
const loadCashflowPage = () =>
  import('./features/cashflow/CashflowPage').then((m) => ({ default: m.CashflowPage }));
const loadHouseholdPage = () =>
  import('./features/household/HouseholdPage').then((m) => ({ default: m.HouseholdPage }));
const loadTaxPage = () =>
  import('./features/tax/TaxPage').then((m) => ({ default: m.TaxPage }));
const loadForecastPage = () =>
  import('./features/forecast/ForecastPage').then((m) => ({ default: m.ForecastPage }));
const loadCalendarPage = () =>
  import('./features/calendar/CalendarPage').then((m) => ({ default: m.CalendarPage }));
const loadStrategiesPage = () =>
  import('./features/strategies/StrategiesPage').then((m) => ({ default: m.StrategiesPage }));
const loadCreditPage = () =>
  import('./features/credit/CreditPage').then((m) => ({ default: m.CreditPage }));
const loadChecklistPage = () =>
  import('./features/checklist/ChecklistPage').then((m) => ({ default: m.ChecklistPage }));
const loadDocumentsPage = () =>
  import('./features/documents/DocumentsPage').then((m) => ({ default: m.DocumentsPage }));
const loadAdvisorPage = () =>
  import('./features/advisor/AdvisorPage').then((m) => ({ default: m.AdvisorPage }));
const loadSettingsPage = () =>
  import('./features/settings/SettingsPage').then((m) => ({ default: m.SettingsPage }));

function tryReloadOnceForStaleChunk(): boolean {
  try {
    const last = Number(sessionStorage.getItem('fin_chunk_reload_at') || '0');
    if (Date.now() - last < 15000) return false;
    sessionStorage.setItem('fin_chunk_reload_at', String(Date.now()));
    window.location.reload();
    return true;
  } catch {
    return false;
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function lazyWithReload<T extends ComponentType<any>>(
  loader: () => Promise<{ default: T }>,
) {
  return lazy(() =>
    loader().catch((err: unknown) => {
      if (isChunkLoadError(err) && tryReloadOnceForStaleChunk()) {
        return new Promise<{ default: T }>(() => {});
      }
      throw err;
    }),
  );
}

const AccountsPage = lazyWithReload(loadAccountsPage);
const PortfolioPage = lazyWithReload(loadPortfolioPage);
const TransactionsPage = lazyWithReload(loadTransactionsPage);
const CashflowPage = lazyWithReload(loadCashflowPage);
const HouseholdPage = lazyWithReload(loadHouseholdPage);
const TaxPage = lazyWithReload(loadTaxPage);
const ForecastPage = lazyWithReload(loadForecastPage);
const CalendarPage = lazyWithReload(loadCalendarPage);
const StrategiesPage = lazyWithReload(loadStrategiesPage);
const CreditPage = lazyWithReload(loadCreditPage);
const ChecklistPage = lazyWithReload(loadChecklistPage);
const DocumentsPage = lazyWithReload(loadDocumentsPage);
const AdvisorPage = lazyWithReload(loadAdvisorPage);
const SettingsPage = lazyWithReload(loadSettingsPage);

function prefetchRoute(route: NavRoute): void {
  switch (route) {
    case 'accounts':
      void loadAccountsPage();
      break;
    case 'portfolio':
      void loadPortfolioPage();
      break;
    case 'transactions':
      void loadTransactionsPage();
      break;
    case 'cashflow':
      void loadCashflowPage();
      break;
    case 'household':
      void loadHouseholdPage();
      break;
    case 'tax':
      void loadTaxPage();
      break;
    case 'forecast':
      void loadForecastPage();
      break;
    case 'calendar':
      void loadCalendarPage();
      break;
    case 'strategies':
      void loadStrategiesPage();
      break;
    case 'credit':
      void loadCreditPage();
      break;
    case 'checklist':
      void loadChecklistPage();
      break;
    case 'documents':
      void loadDocumentsPage();
      break;
    case 'advisor':
      void loadAdvisorPage();
      break;
    case 'settings':
      void loadSettingsPage();
      break;
    default:
      break;
  }
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 60_000,
      gcTime: 10 * 60_000,
      placeholderData: keepPreviousData,
      refetchOnWindowFocus: false,
    },
  },
});

const VALID_ROUTES: readonly NavRoute[] = [
  'overview',
  'accounts',
  'portfolio',
  'transactions',
  'cashflow',
  'tax',
  'forecast',
  'calendar',
  'strategies',
  'credit',
  'checklist',
  'documents',
  'advisor',
  'household',
  'settings',
];

function routeFromPathname(pathname: string): NavRoute {
  const clean = pathname.replace(/^\/+|\/+$/g, '').toLowerCase();
  if (!clean || clean === 'index.html') return 'overview';
  if (clean === 'taxes') return 'tax';
  return (VALID_ROUTES as readonly string[]).includes(clean) ? (clean as NavRoute) : 'overview';
}

function pathForRoute(r: NavRoute): string {
  return r === 'overview' ? '/' : `/${r}`;
}

function FinRoot() {
  const theme = useUiStore((s) => s.theme);
  const scope = useUiStore((s) => s.scope);
  const togglePrivacyMode = useUiStore((s) => s.togglePrivacyMode);
  const idleTimeoutMinutes = useUiStore((s) => s.idleTimeoutMinutes);

  const demoLocked = isDemoModeLocked();
  const [demoMode, setDemoMode] = useState<boolean>(() => isBrowserDemoMode());
  const [demoBannerDismissed, setDemoBannerDismissed] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [session, setSession] = useState<AuthMeResponse | null>(null);
  const [booting, setBooting] = useState(true);
  const [route, setRoute] = useState<NavRoute>(() =>
    typeof window !== 'undefined' ? routeFromPathname(window.location.pathname) : 'overview',
  );

  const navigate = useCallback(
    (next: NavRoute) => {
      startTransition(() => setRoute(next));
      if (typeof window !== 'undefined' && !demoLocked && !demoMode) {
        const targetPath = pathForRoute(next);
        if (window.location.pathname !== targetPath) {
          window.history.pushState({}, '', targetPath);
        }
      }
    },
    [demoLocked, demoMode],
  );

  const handlePrefetchRoute = useCallback(
    (targetRoute: NavRoute) => {
      prefetchRoute(targetRoute);
      prefetchRouteData(queryClient, targetRoute, scope);
    },
    [scope],
  );

  useEffect(() => {
    const onPopState = () => {
      startTransition(() => setRoute(routeFromPathname(window.location.pathname)));
    };
    const onPreloadError = () => {
      tryReloadOnceForStaleChunk();
    };
    window.addEventListener('popstate', onPopState);
    window.addEventListener('vite:preloadError', onPreloadError);
    return () => {
      window.removeEventListener('popstate', onPopState);
      window.removeEventListener('vite:preloadError', onPreloadError);
    };
  }, []);
  const [quickAddOpen, setQuickAddOpen] = useState(false);
  const [sseState, setSseState] = useState<SseConnectionState>('polling');
  const [idleWarningSec, setIdleWarningSec] = useState<number | null>(null);

  const lastActivityRef = useRef<number>(Date.now());

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const loadHealthAndSession = useCallback(async () => {
    try {
      const h = await apiRequest('/api/v1/health', {
        schema: HealthResponseSchema,
        skipAuthRedirect: true,
      });
      setHealth(h);
      if (h.vault_unlocked) {
        try {
          const me = await apiRequest('/api/v1/auth/me', {
            schema: AuthMeResponseSchema,
            skipAuthRedirect: true,
          });
          setSession(me);
        } catch {
          setSession(null);
        }
      } else {
        setSession(null);
      }
    } catch {
      setHealth({
        status: 'unreachable',
        version: '0.1.0',
        vault_initialized: true,
        vault_unlocked: false,
        deployment_mode: 'local',
      });
      setSession(null);
    }
  }, []);

  const handleStartDemo = useCallback(async () => {
    enableBrowserDemoMode();
    setDemoMode(true);
    setDemoBannerDismissed(false);
    clearInMemoryCsrfToken();
    queryClient.clear();
    setRoute('overview');
    await loadHealthAndSession();
  }, [loadHealthAndSession]);

  const handleExitDemo = useCallback(async () => {
    if (demoLocked) return;
    disableBrowserDemoMode();
    setDemoMode(false);
    setDemoBannerDismissed(false);
    stopSyncStream();
    clearInMemoryCsrfToken();
    queryClient.clear();
    setSession(null);
    setIdleWarningSec(null);
    await loadHealthAndSession();
  }, [demoLocked, loadHealthAndSession]);

  const handleLockVault = useCallback(async () => {
    if (demoMode) {
      if (!demoLocked) {
        await handleExitDemo();
      }
      return;
    }
    stopSyncStream();
    try {
      await apiRequest('/api/v1/vault/lock', { method: 'POST', skipAuthRedirect: true });
    } catch {
      // ignore lock errors during forced lock
    } finally {
      clearInMemoryCsrfToken();
      queryClient.clear();
      setSession(null);
      setIdleWarningSec(null);
      setHealth((h) => (h ? { ...h, vault_initialized: true, vault_unlocked: false } : h));
    }
  }, [demoMode, demoLocked, handleExitDemo]);

  // Boot check: health + session
  useEffect(() => {
    setOnUnauthorized(() => {
      if (isBrowserDemoMode()) return;
      stopSyncStream();
      queryClient.clear();
      setSession(null);
    });

    const boot = async () => {
      if (isBrowserDemoMode()) {
        setDemoMode(true);
      }
      await loadHealthAndSession();
      setBooting(false);
    };
    void boot();
  }, [loadHealthAndSession]);

  // SSE stream when unlocked
  useEffect(() => {
    if (!session) return;
    const cleanup = startSyncStream(queryClient, setSseState);
    return cleanup;
  }, [session]);

  // Idle chunk warmup for top 5 routes once unlocked
  useEffect(() => {
    if (!session) return;
    const warmTopRoutes = () => {
      void loadAccountsPage();
      void loadPortfolioPage();
      void loadTransactionsPage();
      void loadCashflowPage();
      void loadChecklistPage();
    };
    const win = window as Window & {
      requestIdleCallback?: (cb: () => void) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    if (typeof win.requestIdleCallback === 'function') {
      const idleId = win.requestIdleCallback(warmTopRoutes);
      return () => {
        win.cancelIdleCallback?.(idleId);
      };
    }
    const timer = setTimeout(warmTopRoutes, 400);
    return () => clearTimeout(timer);
  }, [session]);

  // Global keyboard shortcuts (Cmd/Ctrl+Shift+P, Shift+P, Cmd/Ctrl+Shift+L)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT' ||
        target?.isContentEditable;

      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'p') {
        e.preventDefault();
        togglePrivacyMode();
        return;
      }
      if (!inInput && e.shiftKey && !e.metaKey && !e.ctrlKey && e.key.toLowerCase() === 'p') {
        e.preventDefault();
        togglePrivacyMode();
        return;
      }
      if (session && (e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'l') {
        e.preventDefault();
        void handleLockVault();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [session, togglePrivacyMode, handleLockVault]);

  // Idle auto-lock timer with 60s warning toast
  useEffect(() => {
    if (!session) return;
    lastActivityRef.current = Date.now();

    const bumpActivity = () => {
      lastActivityRef.current = Date.now();
      setIdleWarningSec(null);
    };

    const events = ['mousedown', 'keydown', 'scroll', 'touchstart'] as const;
    events.forEach((ev) => window.addEventListener(ev, bumpActivity, { passive: true }));

    const interval = setInterval(() => {
      const timeoutMs = idleTimeoutMinutes * 60_000;
      const elapsed = Date.now() - lastActivityRef.current;
      const remainingSec = Math.ceil((timeoutMs - elapsed) / 1000);
      if (remainingSec <= 0) {
        void handleLockVault();
      } else if (remainingSec <= 60) {
        setIdleWarningSec(remainingSec);
      }
    }, 1000);

    return () => {
      events.forEach((ev) => window.removeEventListener(ev, bumpActivity));
      clearInterval(interval);
    };
  }, [session, idleTimeoutMinutes, handleLockVault]);

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm" style={{ color: 'var(--text-muted)' }}>
        Connecting to local vault…
      </div>
    );
  }

  if (!session) {
    return (
      <VaultGate
        vaultInitialized={health?.vault_initialized ?? true}
        onStartDemo={() => void handleStartDemo()}
        onUnlocked={(unlockedSession) => {
          setSession(unlockedSession);
          setHealth((h) => (h ? { ...h, vault_initialized: true, vault_unlocked: true } : h));
        }}
      />
    );
  }

  return (
    <>
      {demoMode && !demoBannerDismissed && (
        <div
          role="status"
          data-testid="demo-mode-banner"
          className="w-full border-b px-4 py-1.5 text-xs flex items-center justify-between gap-3"
          style={{
            backgroundColor: 'var(--brand-subtle)',
            borderColor: 'var(--border-subtle)',
            color: 'var(--text-primary)',
          }}
        >
          <span className="font-medium truncate">
            Interactive Demo Mode — Synthetic Data (Zero Download)
          </span>
          <div className="flex items-center gap-2 shrink-0">
            {!demoLocked && (
              <button
                type="button"
                data-testid="exit-demo-btn"
                onClick={() => void handleExitDemo()}
                className="rounded-md border px-2 py-0.5 text-[11px] font-semibold cursor-pointer"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--text-primary)',
                }}
              >
                Exit Demo
              </button>
            )}
            <button
              type="button"
              aria-label="Dismiss demo banner"
              onClick={() => setDemoBannerDismissed(true)}
              className="px-1 text-[11px] cursor-pointer"
              style={{ color: 'var(--text-muted)' }}
            >
              ✕
            </button>
          </div>
        </div>
      )}
      <AppShell
        activeRoute={route}
        onNavigate={navigate}
        onPrefetchRoute={handlePrefetchRoute}
        onOpenQuickAdd={() => setQuickAddOpen(true)}
        onLockVault={() => void handleLockVault()}
        sseState={sseState}
        user={session.user}
      >
        <ErrorBoundary key={route} label={route}>
          <Suspense fallback={<div className="min-h-[420px]" aria-busy="true" />}>
            {route === 'overview' && <OverviewPage onNavigate={navigate} />}
            {route === 'accounts' && (
              <AccountsPage currentUserId={session.user.id} onOpenAdd={() => setQuickAddOpen(true)} />
            )}
            {route === 'portfolio' && <PortfolioPage />}
            {route === 'transactions' && <TransactionsPage />}
            {route === 'cashflow' && <CashflowPage onNavigate={navigate} />}
            {route === 'tax' && <TaxPage />}
            {route === 'forecast' && <ForecastPage />}
            {route === 'calendar' && <CalendarPage onNavigate={navigate} />}
            {route === 'strategies' && <StrategiesPage onNavigate={navigate} />}
            {route === 'credit' && <CreditPage />}
            {route === 'checklist' && (
              <ChecklistPage currentUserId={session.user.id} onNavigate={navigate} />
            )}
            {route === 'documents' && <DocumentsPage currentUserId={session.user.id} />}
            {route === 'advisor' && <AdvisorPage onNavigate={navigate} />}
            {route === 'household' && <HouseholdPage session={session} />}
            {route === 'settings' && (
              <SettingsPage session={session} onLockVault={() => void handleLockVault()} />
            )}
          </Suspense>
        </ErrorBoundary>
      </AppShell>

      <QuickAddModal open={quickAddOpen} onClose={() => setQuickAddOpen(false)} />

      {idleWarningSec !== null && (
        <div
          role="status"
          className="fixed bottom-20 md:bottom-5 right-5 z-50 rounded-xl border px-4 py-3 text-xs flex items-center gap-3"
          style={{
            backgroundColor: 'var(--bg-surface-elevated)',
            borderColor: 'var(--border-strong)',
            boxShadow: 'var(--shadow-popover)',
          }}
        >
          <span>Vault will lock in {idleWarningSec}s due to inactivity.</span>
          <button
            type="button"
            onClick={() => {
              lastActivityRef.current = Date.now();
              setIdleWarningSec(null);
            }}
            className="font-semibold underline cursor-pointer"
            style={{ color: 'var(--brand-primary)' }}
          >
            Stay Unlocked
          </button>
        </div>
      )}
    </>
  );
}

export function App() {
  return (
    <ErrorBoundary label="Fin application">
      <QueryClientProvider client={queryClient}>
        <FinRoot />
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
export default App;
