import { useEffect, useState, type ReactNode } from 'react';
import {
  Calculator,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  FileText,
  Landmark,
  LayoutDashboard,
  Lock,
  Moon,
  MoreHorizontal,
  PieChart,
  Plus,
  Search,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Sun,
  TrendingUp,
  Users,
  Wallet,
  X,
} from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { apiRequest } from '../../lib/api-client';
import { useUiStore } from '../../stores/ui-store';
import { useAdvisorStreamStore } from '../../stores/advisor-stream-store';
import { ScopeSwitcher } from '../ui/ScopeSwitcher';
import { MemberAvatar } from '../ui/MemberAvatar';
import { FinBrandMark } from '../ui/FinBrandMark';
import { CommandPalette } from '../ui/CommandPalette';
import { NotificationBell } from './NotificationBell';
import type { SseConnectionState } from '../../lib/sse';
import { AuthMeResponseSchema, ChecklistResponseSchema, type UserDTO } from '../../types/api';

export type NavRoute =
  | 'overview'
  | 'accounts'
  | 'portfolio'
  | 'transactions'
  | 'cashflow'
  | 'tax'
  | 'forecast'
  | 'calendar'
  | 'strategies'
  | 'credit'
  | 'checklist'
  | 'documents'
  | 'advisor'
  | 'household'
  | 'settings';

export function resolveWorkspaceRoute(route: NavRoute): NavRoute {
  if (route === 'transactions' || route === 'calendar') return 'cashflow';
  if (route === 'strategies' || route === 'credit') return 'forecast';
  return route;
}

interface AppShellProps {
  activeRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  onNavigateDeepLink?: (target: string) => void;
  onSelectTaxYear?: (year: number) => void;
  onSelectAccount?: (accountId: string) => void;
  onPrefetchRoute?: (route: NavRoute) => void;
  onOpenQuickAdd: () => void;
  onLockVault: () => void;
  sseState: SseConnectionState;
  user: UserDTO;
  children: ReactNode;
}

export const PRIMARY_WORKSPACES: { id: NavRoute; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'tax', label: 'Taxes', icon: Calculator },
  { id: 'advisor', label: 'Advisor', icon: Sparkles },
  { id: 'forecast', label: 'Plan', icon: TrendingUp },
  { id: 'accounts', label: 'Accounts', icon: Wallet },
  { id: 'portfolio', label: 'Portfolio', icon: PieChart },
  { id: 'cashflow', label: 'Cashflow', icon: Landmark },
  { id: 'documents', label: 'Vault', icon: FileText },
  { id: 'checklist', label: 'Checklist', icon: CheckSquare },
];

export const FOOTER_NAV: { id: NavRoute; label: string; icon: typeof Users }[] = [
  { id: 'household', label: 'Household', icon: Users },
  { id: 'settings', label: 'Settings', icon: Settings },
];

const ROUTE_TITLES: Record<NavRoute, string> = {
  overview: 'Overview',
  accounts: 'Accounts',
  portfolio: 'Portfolio',
  cashflow: 'Cashflow',
  transactions: 'Cashflow · Transactions',
  calendar: 'Cashflow · Calendar',
  tax: 'Taxes',
  forecast: 'Plan',
  strategies: 'Plan · Strategies',
  credit: 'Plan · Credit Rating',
  advisor: 'Advisor',
  documents: 'Vault',
  checklist: 'Checklist',
  household: 'Household',
  settings: 'Settings',
};

export function AppShell({
  activeRoute,
  onNavigate,
  onNavigateDeepLink,
  onSelectTaxYear,
  onSelectAccount,
  onPrefetchRoute,
  onOpenQuickAdd,
  onLockVault,
  sseState,
  user,
  children,
}: AppShellProps) {
  const theme = useUiStore((s) => s.theme);
  const toggleTheme = useUiStore((s) => s.toggleTheme);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const togglePrivacyMode = useUiStore((s) => s.togglePrivacyMode);
  const sidebarCollapsed = useUiStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useUiStore((s) => s.toggleSidebar);
  const setDashboardCustomizeMode = useUiStore((s) => s.setDashboardCustomizeMode);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target?.tagName === 'INPUT' ||
        target?.tagName === 'TEXTAREA' ||
        target?.tagName === 'SELECT' ||
        target?.isContentEditable;
      if (!inInput && (e.metaKey || e.ctrlKey) && !e.shiftKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      } else if (e.key === 'Escape' && moreOpen) {
        setMoreOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [moreOpen]);

  const meQuery = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: () => apiRequest('/api/v1/auth/me', { schema: AuthMeResponseSchema }),
    staleTime: 60_000,
  });
  const activeUser = meQuery.data?.user ?? user;

  const checklistBadgeQuery = useQuery({
    queryKey: ['checklist', 'badge'],
    queryFn: () => apiRequest('/api/v1/checklist', { schema: ChecklistResponseSchema }),
    staleTime: 30_000,
  });
  const checklistItems =
    (checklistBadgeQuery.data?.items?.length
      ? checklistBadgeQuery.data.items
      : checklistBadgeQuery.data?.tasks) ?? [];
  const pendingTodoCount =
    checklistBadgeQuery.data?.pending_count ??
    checklistItems.filter((i) => i.status === 'pending').length ??
    0;

  const activeWorkspace = resolveWorkspaceRoute(activeRoute);
  const mobileTitle =
    activeRoute === 'overview' ? 'Overview' : (ROUTE_TITLES[activeRoute] ?? 'Overview');
  const pageTitle =
    activeRoute === 'overview'
      ? `Welcome ${activeUser.display_name}`
      : ROUTE_TITLES[activeRoute] ?? 'Overview';

  const mobileTabs = [
    PRIMARY_WORKSPACES[0]!, // Overview
    PRIMARY_WORKSPACES[1]!, // Taxes
    PRIMARY_WORKSPACES[2]!, // Advisor (center slot)
    PRIMARY_WORKSPACES[3]!, // Plan
  ];
  const mobileTabIds = new Set(mobileTabs.map((t) => t.id));
  const mobileMoreItems: { id: NavRoute; label: string; sublabel?: string; icon: typeof Users }[] = [
    ...PRIMARY_WORKSPACES.filter((item) => !mobileTabIds.has(item.id)),
    { id: 'household', label: 'Household', sublabel: activeUser.display_name, icon: Users },
    FOOTER_NAV[1]!, // Settings
  ];
  const isMoreRouteActive = mobileMoreItems.some((item) => item.id === activeWorkspace);
  const hasActiveAdvisorStream = useAdvisorStreamStore(
    (s) => Object.keys(s.streamingByThread).length > 0,
  );

  return (
    <div className="min-h-screen flex flex-col md:flex-row">
      {/* Desktop / Tablet Sidebar */}
      <aside
        className={`hidden md:flex flex-col shrink-0 border-r transition-all duration-150 ${
          sidebarCollapsed ? 'w-16' : 'w-[228px]'
        }`}
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
        }}
      >
        <div
          className={`flex items-center border-b ${
            sidebarCollapsed ? 'flex-col justify-center gap-1.5 py-2.5 px-2' : 'h-14 justify-between px-4'
          }`}
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <button
            type="button"
            onClick={() => onNavigate('overview')}
            aria-label="Go to Overview"
            data-testid="brand-home-btn"
            className="flex items-center shrink-0 cursor-pointer hover:opacity-85"
          >
            <FinBrandMark size="md" showWordmark={!sidebarCollapsed} />
          </button>
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="p-1 rounded-md cursor-pointer hover:opacity-80 shrink-0"
            style={{ color: 'var(--text-muted)' }}
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 p-2.5 space-y-1" aria-label="Primary navigation">
          {PRIMARY_WORKSPACES.map((item) => {
            const Icon = item.icon;
            const active = activeWorkspace === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`nav-${item.id}`}
                onClick={() => onNavigate(item.id)}
                onMouseEnter={() => onPrefetchRoute?.(item.id)}
                onFocus={() => onPrefetchRoute?.(item.id)}
                className="w-full flex items-center justify-between gap-2 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors cursor-pointer"
                style={
                  active
                    ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                    : { color: 'var(--text-secondary)' }
                }
              >
                <span className="flex items-center gap-3 min-w-0">
                  <Icon className="h-4 w-4 shrink-0" />
                  {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                </span>
                {item.id === 'advisor' && hasActiveAdvisorStream && (
                  <span
                    data-testid="advisor-streaming-dot-desktop"
                    aria-label="Advisor streaming in background"
                    className="h-2 w-2 rounded-full animate-pulse shrink-0"
                    style={{ backgroundColor: 'var(--brand-primary)' }}
                  />
                )}
                {!sidebarCollapsed && item.id === 'checklist' && pendingTodoCount > 0 && (
                  <span
                    data-testid="sidebar-checklist-badge"
                    className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums"
                    style={{
                      backgroundColor: active ? 'var(--brand-primary)' : 'var(--bg-surface-subtle)',
                      color: active ? '#ffffff' : 'var(--text-secondary)',
                    }}
                  >
                    {pendingTodoCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        {/* Sidebar Footer Utilities */}
        <div
          className="p-2.5 border-t space-y-1"
          style={{ borderColor: 'var(--border-subtle)' }}
          aria-label="Utility navigation"
        >
          <button
            type="button"
            data-testid="sidebar-customize-dashboard-btn"
            onClick={() => {
              setDashboardCustomizeMode(true);
              onNavigate('overview');
            }}
            className="w-full flex items-center gap-3 rounded-[10px] px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer"
            style={{ color: 'var(--text-secondary)' }}
          >
            <SlidersHorizontal className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span>Customize Dashboard</span>}
          </button>

          {FOOTER_NAV.map((item) => {
            const Icon = item.icon;
            const active = activeWorkspace === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`nav-${item.id}`}
                onClick={() => onNavigate(item.id)}
                onMouseEnter={() => onPrefetchRoute?.(item.id)}
                onFocus={() => onPrefetchRoute?.(item.id)}
                className="w-full flex items-center gap-3 rounded-[10px] px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer"
                style={
                  active
                    ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                    : { color: 'var(--text-secondary)' }
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed && <span>{item.label}</span>}
              </button>
            );
          })}

          <div
            className="pt-2 mt-1 border-t px-2 text-xs flex items-center gap-2"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
          >
            <span
              className="h-2 w-2 rounded-full shrink-0"
              style={{
                backgroundColor:
                  sseState === 'connected' ? 'var(--status-fresh)' : 'var(--status-stale)',
              }}
            />
            {!sidebarCollapsed && (
              <span className="truncate">
                {user.display_name} · Vault OK
              </span>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 pb-20 md:pb-0">
        {/* Sticky 56px Top Command Bar */}
        <header
          className="sticky top-0 z-20 min-h-14 border-b px-3 sm:px-4 md:px-6 flex items-center justify-between gap-2 sm:gap-3"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="flex items-center gap-2 md:gap-3 min-w-0">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="Go to Overview"
              data-testid="mobile-brand-home-btn"
              className="md:hidden shrink-0 inline-flex items-center justify-center min-h-[44px] min-w-[40px] cursor-pointer hover:opacity-85"
            >
              <FinBrandMark size="sm" showWordmark={false} testId="fin-brand-lockup-mobile" />
            </button>
            <h1 className="text-base sm:text-lg font-semibold tracking-tight truncate">
              <span className="sm:hidden">{mobileTitle}</span>
              <span className="hidden sm:inline">{pageTitle}</span>
            </h1>
            <div className="shrink-0">
              <ScopeSwitcher />
            </div>
          </div>

          <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
            <button
              type="button"
              data-testid="command-palette-trigger"
              onClick={() => setPaletteOpen(true)}
              title="Search & Quick Jump (⌘K)"
              aria-label="Open command palette"
              className="inline-flex items-center justify-center gap-1.5 rounded-lg min-h-[44px] min-w-[44px] sm:min-h-0 sm:min-w-0 p-2 sm:px-2.5 sm:py-1 text-xs font-medium cursor-pointer transition-colors hover:bg-[var(--bg-surface-subtle)]"
              style={{
                color: 'var(--text-secondary)',
              }}
            >
              <Search className="h-4 w-4 sm:h-3.5 sm:w-3.5" />
              <span className="hidden sm:inline">Jump</span>
              <kbd className="hidden sm:inline text-[10px] font-mono-ticker opacity-80">⌘K</kbd>
            </button>

            <button
              type="button"
              data-testid="topbar-checklist-badge"
              onClick={() => onNavigate('checklist')}
              title="Open Per-Profile Financial Checklist"
              className="hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors"
              style={
                pendingTodoCount > 0
                  ? {
                      borderColor: 'var(--brand-primary)',
                      backgroundColor: 'var(--brand-subtle)',
                      color: 'var(--brand-primary)',
                    }
                  : {
                      borderColor: 'var(--border-subtle)',
                      color: 'var(--text-secondary)',
                    }
              }
            >
              <CheckSquare className="h-3.5 w-3.5" />
              <span className="tabular-nums">{pendingTodoCount}</span>
              <span className="hidden sm:inline">To-Do</span>
            </button>

            {privacyMode && (
              <span
                className="hidden sm:inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium"
                style={{
                  backgroundColor: 'var(--scope-household-bg)',
                  color: 'var(--scope-household)',
                }}
              >
                Privacy On
              </span>
            )}

            <NotificationBell onNavigate={onNavigate} onNavigateDeepLink={onNavigateDeepLink} />

            <button
              type="button"
              data-testid="privacy-toggle"
              onClick={togglePrivacyMode}
              title="Toggle Privacy Mode (Shift+P)"
              aria-label={privacyMode ? 'Disable privacy mode' : 'Enable privacy mode'}
              className="hidden sm:inline-flex items-center justify-center p-2 rounded-lg cursor-pointer transition-colors hover:bg-[var(--bg-surface-subtle)]"
              style={{
                backgroundColor: privacyMode ? 'var(--brand-subtle)' : 'transparent',
                color: privacyMode ? 'var(--brand-primary)' : 'var(--text-secondary)',
              }}
            >
              {privacyMode ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>

            <button
              type="button"
              data-testid="theme-toggle"
              onClick={toggleTheme}
              title="Toggle Light/Dark theme"
              aria-label="Toggle theme"
              className="hidden sm:inline-flex p-2 rounded-lg cursor-pointer transition-colors hover:bg-[var(--bg-surface-subtle)]"
              style={{
                color: 'var(--text-secondary)',
              }}
            >
              {theme === 'light' ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>

            <button
              type="button"
              data-testid="quick-add-btn"
              onClick={onOpenQuickAdd}
              aria-label="Add Account"
              className="hidden sm:inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white cursor-pointer transition-colors"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              <span>Account</span>
              <Plus className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => onNavigate('household')}
              title={`${activeUser.display_name} — Household Profile`}
              aria-label="Open Household Profile"
              className="hidden sm:inline-flex rounded-full cursor-pointer"
            >
              <MemberAvatar
                displayName={activeUser.display_name}
                avatarDataUrl={activeUser.avatar_data_url ?? undefined}
                avatarColor={activeUser.avatar_color ?? undefined}
                size="sm"
              />
            </button>

            <button
              type="button"
              data-testid="lock-vault-btn"
              onClick={onLockVault}
              title="Lock Vault (Cmd/Ctrl+Shift+L)"
              aria-label="Lock Vault"
              className="hidden sm:inline-flex items-center justify-center p-2 rounded-lg cursor-pointer transition-colors hover:bg-[var(--bg-surface-subtle)]"
              style={{
                color: 'var(--text-secondary)',
              }}
            >
              <Lock className="h-4 w-4" />
            </button>
          </div>
        </header>

        {/* Main Canvas */}
        <main
          className="flex-1 w-full max-w-[1440px] mx-auto p-3.5 sm:p-4 md:p-6 overflow-x-hidden"
          style={{ scrollbarGutter: 'stable' }}
        >
          {children}
        </main>
      </div>

      {/* Mobile Bottom Tab Bar */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-20 min-h-16 pb-[env(safe-area-inset-bottom)] border-t grid grid-cols-5 backdrop-blur-md"
        style={{
          backgroundColor: 'color-mix(in srgb, var(--bg-surface) 92%, transparent)',
          borderColor: 'var(--border-subtle)',
        }}
        aria-label="Mobile navigation"
      >
        {mobileTabs.map((item) => {
          const Icon = item.icon;
          const active = activeWorkspace === item.id;
          const isCenterAdvisor = item.id === 'advisor';
          return (
            <button
              key={item.id}
              type="button"
              data-testid={`mobile-nav-${item.id}`}
              onPointerDown={() => onPrefetchRoute?.(item.id)}
              onClick={() => {
                setMoreOpen(false);
                onNavigate(item.id);
              }}
              className="min-h-[44px] flex flex-col items-center justify-center gap-1 text-[11px] font-medium cursor-pointer"
              style={{ color: active ? 'var(--brand-primary)' : 'var(--text-muted)' }}
            >
              {isCenterAdvisor ? (
                <span
                  className="relative inline-flex items-center justify-center rounded-full px-2.5 py-0.5"
                  style={{
                    backgroundColor: active ? 'var(--brand-primary)' : 'var(--brand-subtle)',
                    color: active ? '#fff' : 'var(--brand-primary)',
                  }}
                >
                  <Icon className="h-4 w-4" />
                  {hasActiveAdvisorStream && (
                    <span
                      data-testid="advisor-streaming-dot-mobile"
                      aria-label="Advisor streaming in background"
                      className="absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full animate-pulse"
                      style={{ backgroundColor: 'var(--fin-gain)' }}
                    />
                  )}
                </span>
              ) : (
                <Icon className="h-5 w-5" />
              )}
              <span>{item.label}</span>
            </button>
          );
        })}
        <button
          type="button"
          data-testid="mobile-more-btn"
          aria-expanded={moreOpen}
          onClick={() => setMoreOpen((v) => !v)}
          className="relative min-h-[44px] flex flex-col items-center justify-center gap-1 text-[11px] font-medium cursor-pointer"
          style={{ color: moreOpen || isMoreRouteActive ? 'var(--brand-primary)' : 'var(--text-muted)' }}
        >
          <span className="relative inline-flex">
            <MoreHorizontal className="h-5 w-5" />
            {pendingTodoCount > 0 && (
              <span
                data-testid="mobile-more-badge"
                className="absolute -top-1 -right-2.5 min-w-[16px] h-4 px-1 rounded-full text-[9px] font-bold text-white flex items-center justify-center tabular-nums"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                {pendingTodoCount}
              </span>
            )}
          </span>
          <span>More</span>
        </button>
      </nav>

      {/* Mobile "More" Bottom Sheet Drawer */}
      {moreOpen && (
        <div
          className="md:hidden fixed inset-0 z-40 flex items-end bg-black/45"
          onClick={() => setMoreOpen(false)}
        >
          <div
            data-testid="mobile-more-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="More workspaces"
            onClick={(e) => e.stopPropagation()}
            className="w-full rounded-t-2xl border-t p-4 pb-6 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Workspaces &amp; Utilities</span>
              <button
                type="button"
                aria-label="Close more menu"
                onClick={() => setMoreOpen(false)}
                className="p-1.5 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Quick Actions Grid */}
            <div className="grid grid-cols-4 gap-2">
              <button
                type="button"
                data-testid="mobile-more-privacy-toggle"
                onClick={togglePrivacyMode}
                className="flex flex-col items-center justify-center gap-1 rounded-xl border py-2.5 text-[11px] font-medium cursor-pointer"
                style={{
                  borderColor: privacyMode ? 'var(--brand-primary)' : 'var(--border-subtle)',
                  backgroundColor: privacyMode ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                  color: privacyMode ? 'var(--brand-primary)' : 'var(--text-primary)',
                }}
              >
                {privacyMode ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                <span>Privacy</span>
              </button>
              <button
                type="button"
                data-testid="mobile-more-quick-add"
                onClick={() => {
                  setMoreOpen(false);
                  onOpenQuickAdd();
                }}
                className="flex flex-col items-center justify-center gap-1 rounded-xl border py-2.5 text-[11px] font-medium cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-primary)',
                }}
              >
                <Plus className="h-4 w-4" />
                <span>Add Acct</span>
              </button>
              <button
                type="button"
                data-testid="mobile-more-theme-toggle"
                onClick={toggleTheme}
                className="flex flex-col items-center justify-center gap-1 rounded-xl border py-2.5 text-[11px] font-medium cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-primary)',
                }}
              >
                {theme === 'light' ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
                <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
              </button>
              <button
                type="button"
                data-testid="mobile-more-lock-vault"
                onClick={() => {
                  setMoreOpen(false);
                  onLockVault();
                }}
                className="flex flex-col items-center justify-center gap-1 rounded-xl border py-2.5 text-[11px] font-medium cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--text-primary)',
                }}
              >
                <Lock className="h-4 w-4" />
                <span>Lock</span>
              </button>
            </div>

            <button
              type="button"
              data-testid="mobile-more-customize"
              onClick={() => {
                setMoreOpen(false);
                setDashboardCustomizeMode(true);
                onNavigate('overview');
              }}
              className="w-full flex items-center justify-between rounded-xl border px-3 py-2 text-xs font-medium cursor-pointer"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-primary)',
              }}
            >
              <span className="flex items-center gap-2">
                <SlidersHorizontal className="h-4 w-4" />
                <span>Customize Dashboard</span>
              </span>
              <span style={{ color: 'var(--brand-primary)' }}>Edit</span>
            </button>

            <div className="grid grid-cols-2 gap-2">
              {mobileMoreItems.map((item) => {
                const Icon = item.icon;
                const active = activeWorkspace === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    data-testid={`mobile-more-nav-${item.id}`}
                    onClick={() => {
                      onNavigate(item.id);
                      setMoreOpen(false);
                    }}
                    className="flex items-center justify-between gap-2 rounded-xl border px-3 py-2.5 text-left text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: active ? 'var(--brand-primary)' : 'var(--border-subtle)',
                      backgroundColor: active ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                      color: active ? 'var(--brand-primary)' : 'var(--text-primary)',
                    }}
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <Icon className="h-4 w-4 shrink-0" />
                      <span className="truncate">
                        {item.label}
                        {item.sublabel ? ` (${item.sublabel})` : ''}
                      </span>
                    </span>
                    {item.id === 'checklist' && pendingTodoCount > 0 && (
                      <span
                        className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums"
                        style={{
                          backgroundColor: 'var(--brand-primary)',
                          color: '#ffffff',
                        }}
                      >
                        {pendingTodoCount}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigate={onNavigate}
        {...(onSelectTaxYear !== undefined ? { onSelectTaxYear } : {})}
        {...(onSelectAccount !== undefined ? { onSelectAccount } : {})}
        onLockVault={onLockVault}
      />
    </div>
  );
}
