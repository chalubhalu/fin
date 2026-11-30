import type { ReactNode } from 'react';
import {
  ArrowLeftRight,
  Calculator,
  CalendarDays,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Compass,
  Eye,
  EyeOff,
  FileText,
  Landmark,
  LayoutDashboard,
  Lock,
  Moon,
  PieChart,
  Plus,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  TrendingUp,
  Users,
  Wallet,
} from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { apiRequest } from '../../lib/api-client';
import { useUiStore } from '../../stores/ui-store';
import { ScopeSwitcher } from '../ui/ScopeSwitcher';
import { MemberAvatar } from '../ui/MemberAvatar';
import { FinBrandMark } from '../ui/FinBrandMark';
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

interface AppShellProps {
  activeRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  onPrefetchRoute?: (route: NavRoute) => void;
  onOpenQuickAdd: () => void;
  onLockVault: () => void;
  sseState: SseConnectionState;
  user: UserDTO;
  children: ReactNode;
}

const PRIMARY_NAV: { id: NavRoute; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'checklist', label: 'To-Do Checklist', icon: CheckSquare },
  { id: 'advisor', label: 'My Advisor', icon: Sparkles },
];

const SERVICES_NAV: { id: NavRoute; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'portfolio', label: 'Portfolios', icon: PieChart },
  { id: 'forecast', label: 'Forecast & Goals', icon: TrendingUp },
  { id: 'calendar', label: 'Calendar', icon: CalendarDays },
  { id: 'strategies', label: 'Strategies', icon: Compass },
  { id: 'credit', label: 'Credit Rating', icon: ShieldCheck },
  { id: 'tax', label: 'Taxes', icon: Calculator },
  { id: 'cashflow', label: 'Cashflow', icon: Landmark },
];

const UTILITY_NAV: { id: NavRoute; label: string; icon: typeof Users }[] = [
  { id: 'accounts', label: 'Accounts', icon: Wallet },
  { id: 'transactions', label: 'Transactions', icon: ArrowLeftRight },
  { id: 'documents', label: 'Documents Vault', icon: FileText },
  { id: 'household', label: 'Household', icon: Users },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function AppShell({
  activeRoute,
  onNavigate,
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

  const pageTitle =
    activeRoute === 'overview'
      ? `Welcome ${activeUser.display_name}`
      : [...PRIMARY_NAV, ...SERVICES_NAV, ...UTILITY_NAV].find((n) => n.id === activeRoute)?.label ??
        'Dashboard';

  return (
    <div className="min-h-screen flex flex-col md:flex-row">
      {/* Desktop / Tablet Sidebar */}
      <aside
        className={`hidden md:flex flex-col shrink-0 border-r transition-all duration-150 ${
          sidebarCollapsed ? 'w-16' : 'w-[232px]'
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
            aria-label="Go to Dashboard"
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
          {PRIMARY_NAV.map((item) => {
            const Icon = item.icon;
            const active = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`nav-${item.id}`}
                onClick={() => onNavigate(item.id)}
                onMouseEnter={() => onPrefetchRoute?.(item.id)}
                onFocus={() => onPrefetchRoute?.(item.id)}
                className="w-full flex items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors cursor-pointer"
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

          <div className="my-2.5 border-t" style={{ borderColor: 'var(--border-subtle)' }} />
          {!sidebarCollapsed && (
            <div
              className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider"
              style={{ color: 'var(--text-muted)' }}
            >
              Services
            </div>
          )}
          {SERVICES_NAV.map((item) => {
            const Icon = item.icon;
            const active = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`nav-${item.id}`}
                onClick={() => onNavigate(item.id)}
                onMouseEnter={() => onPrefetchRoute?.(item.id)}
                onFocus={() => onPrefetchRoute?.(item.id)}
                className="w-full flex items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors cursor-pointer"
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

          <div className="my-2.5 border-t" style={{ borderColor: 'var(--border-subtle)' }} />
          {!sidebarCollapsed && (
            <div
              className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider"
              style={{ color: 'var(--text-muted)' }}
            >
              Accounts
            </div>
          )}

          {UTILITY_NAV.map((item) => {
            const Icon = item.icon;
            const active = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                data-testid={`nav-${item.id}`}
                onClick={() => onNavigate(item.id)}
                onMouseEnter={() => onPrefetchRoute?.(item.id)}
                onFocus={() => onPrefetchRoute?.(item.id)}
                className="w-full flex items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium transition-colors cursor-pointer"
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
        </nav>

        <div
          className="p-3 border-t text-xs flex items-center gap-2"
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
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 pb-16 md:pb-0">
        {/* Sticky 56px Top Command Bar */}
        <header
          className="sticky top-0 z-20 h-14 border-b px-4 md:px-6 flex items-center justify-between gap-3"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          <div className="flex items-center gap-2.5 md:gap-3 min-w-0">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="Go to Dashboard"
              data-testid="mobile-brand-home-btn"
              className="md:hidden shrink-0 cursor-pointer hover:opacity-85"
            >
              <FinBrandMark size="sm" compact testId="fin-brand-lockup-mobile" />
            </button>
            <h1 className="text-lg font-semibold tracking-tight truncate">{pageTitle}</h1>
            <div className="hidden sm:block">
              <ScopeSwitcher />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              data-testid="topbar-checklist-badge"
              onClick={() => onNavigate('checklist')}
              title="Open Per-Profile Financial Checklist"
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors"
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

            <button
              type="button"
              data-testid="privacy-toggle"
              onClick={togglePrivacyMode}
              title="Toggle Privacy Mode (Shift+P)"
              aria-label={privacyMode ? 'Disable privacy mode' : 'Enable privacy mode'}
              className="p-2 rounded-lg border cursor-pointer transition-colors"
              style={{
                borderColor: 'var(--border-subtle)',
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
              className="p-2 rounded-lg border cursor-pointer transition-colors"
              style={{
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              {theme === 'light' ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>

            <button
              type="button"
              data-testid="quick-add-btn"
              onClick={onOpenQuickAdd}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white cursor-pointer transition-colors"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              <span className="hidden sm:inline">Account</span>
              <Plus className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => onNavigate('household')}
              title={`${activeUser.display_name} — Household Profile`}
              aria-label="Open Household Profile"
              className="rounded-full cursor-pointer"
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
              className="p-2 rounded-lg border cursor-pointer transition-colors"
              style={{
                borderColor: 'var(--border-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              <Lock className="h-4 w-4" />
            </button>
          </div>
        </header>

        {/* Mobile Scope Switcher Bar */}
        <div
          className="sm:hidden px-4 py-2 border-b flex justify-center"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <ScopeSwitcher />
        </div>

        {/* Main Canvas */}
        <main
          className="flex-1 w-full max-w-[1440px] mx-auto p-4 md:p-6"
          style={{ scrollbarGutter: 'stable' }}
        >
          {children}
        </main>
      </div>

      {/* Mobile Bottom Tab Bar */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-20 h-16 border-t grid grid-cols-5"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
        }}
        aria-label="Mobile navigation"
      >
        {PRIMARY_NAV.map((item) => {
          const Icon = item.icon;
          const active = activeRoute === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onNavigate(item.id)}
              className="flex flex-col items-center justify-center gap-1 text-[11px] font-medium cursor-pointer"
              style={{ color: active ? 'var(--brand-primary)' : 'var(--text-muted)' }}
            >
              <Icon className="h-5 w-5" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
