import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { ViewScope } from '../types/api';

/**
 * SEC-08: Strictly non-sensitive UI preferences ONLY.
 * Zero tokens, credentials, account numbers, balances, or PII may be stored here.
 */
export const DEFAULT_DASHBOARD_ORDER = [
  'net_worth',
  'cashflow_snapshot',
  'portfolio_summary',
  'pending_actions',
  'tax_readiness',
  'accounts_overview',
] as const;

export type DashboardWidgetId = (typeof DEFAULT_DASHBOARD_ORDER)[number];

const KNOWN_DASHBOARD_WIDGETS = new Set<string>(DEFAULT_DASHBOARD_ORDER);

function sanitizeWidgetIds(ids: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const id of ids) {
    if (KNOWN_DASHBOARD_WIDGETS.has(id) && !seen.has(id)) {
      seen.add(id);
      out.push(id);
    }
  }
  return out;
}

interface UiPreferencesState {
  theme: 'light' | 'dark';
  privacyMode: boolean;
  strictPrivacyCharts: boolean;
  sidebarCollapsed: boolean;
  idleTimeoutMinutes: number;
  scope: ViewScope;
  cashflowFocusSection: 'income' | 'fixed' | 'everyday' | 'sporadic' | null;
  cashflowFocusTab: 'model' | 'flex' | 'bars' | 'sankey' | null;
  cashflowFocusMonth: string | null;
  cashflowFocusTimeframe: '1m' | '3m' | '6m' | '1y' | 'plan' | null;
  focusDocumentId: string | null;
  dashboardOrder: string[];
  hiddenDashboardWidgets: string[];
  dashboardCustomizeMode: boolean;
  pendingAdvisorPrompt: string | null;
  setTheme: (theme: 'light' | 'dark') => void;
  toggleTheme: () => void;
  setPrivacyMode: (enabled: boolean) => void;
  togglePrivacyMode: () => void;
  setStrictPrivacyCharts: (enabled: boolean) => void;
  toggleSidebar: () => void;
  setIdleTimeoutMinutes: (mins: number) => void;
  setScope: (scope: ViewScope) => void;
  setCashflowFocusSection: (section: 'income' | 'fixed' | 'everyday' | 'sporadic' | null) => void;
  setCashflowFocusTab: (tab: 'model' | 'flex' | 'bars' | 'sankey' | null) => void;
  setCashflowFocusMonth: (month: string | null) => void;
  setCashflowFocusTimeframe: (tf: '1m' | '3m' | '6m' | '1y' | 'plan' | null) => void;
  setFocusDocumentId: (docId: string | null) => void;
  setDashboardOrder: (order: string[]) => void;
  toggleDashboardWidget: (widgetId: string) => void;
  resetDashboardLayout: () => void;
  setDashboardCustomizeMode: (enabled: boolean) => void;
  setPendingAdvisorPrompt: (prompt: string | null) => void;
}

export const useUiStore = create<UiPreferencesState>()(
  persist(
    (set) => ({
      theme: 'light',
      privacyMode: false,
      strictPrivacyCharts: false,
      sidebarCollapsed: false,
      idleTimeoutMinutes: 15,
      scope: 'household',
      cashflowFocusSection: null,
      cashflowFocusTab: null,
      cashflowFocusMonth: null,
      cashflowFocusTimeframe: null,
      focusDocumentId: null,
      dashboardOrder: [...DEFAULT_DASHBOARD_ORDER],
      hiddenDashboardWidgets: [],
      dashboardCustomizeMode: false,
      pendingAdvisorPrompt: null,
      setTheme: (theme) => set({ theme }),
      toggleTheme: () => set((s) => ({ theme: s.theme === 'light' ? 'dark' : 'light' })),
      setPrivacyMode: (privacyMode) => set({ privacyMode }),
      togglePrivacyMode: () => set((s) => ({ privacyMode: !s.privacyMode })),
      setStrictPrivacyCharts: (strictPrivacyCharts) => set({ strictPrivacyCharts }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setIdleTimeoutMinutes: (idleTimeoutMinutes) => set({ idleTimeoutMinutes }),
      setScope: (scope) => set({ scope }),
      setCashflowFocusSection: (cashflowFocusSection) => set({ cashflowFocusSection }),
      setCashflowFocusTab: (cashflowFocusTab) => set({ cashflowFocusTab }),
      setCashflowFocusMonth: (cashflowFocusMonth) => set({ cashflowFocusMonth }),
      setCashflowFocusTimeframe: (cashflowFocusTimeframe) => set({ cashflowFocusTimeframe }),
      setFocusDocumentId: (focusDocumentId) => set({ focusDocumentId }),
      setDashboardOrder: (order) => {
        const sanitized = sanitizeWidgetIds(order);
        for (const id of DEFAULT_DASHBOARD_ORDER) {
          if (!sanitized.includes(id)) sanitized.push(id);
        }
        set({ dashboardOrder: sanitized });
      },
      setDashboardCustomizeMode: (dashboardCustomizeMode) => set({ dashboardCustomizeMode }),
      setPendingAdvisorPrompt: (pendingAdvisorPrompt) => set({ pendingAdvisorPrompt }),
      toggleDashboardWidget: (widgetId) =>
        set((s) => {
          if (!KNOWN_DASHBOARD_WIDGETS.has(widgetId)) return s;
          const isHidden = s.hiddenDashboardWidgets.includes(widgetId);
          return {
            hiddenDashboardWidgets: isHidden
              ? s.hiddenDashboardWidgets.filter((id) => id !== widgetId)
              : [...s.hiddenDashboardWidgets, widgetId],
          };
        }),
      resetDashboardLayout: () =>
        set({
          dashboardOrder: [...DEFAULT_DASHBOARD_ORDER],
          hiddenDashboardWidgets: [],
        }),
    }),
    {
      name: 'fin-ui-prefs',
      partialize: (state) => ({
        theme: state.theme,
        privacyMode: state.privacyMode,
        strictPrivacyCharts: state.strictPrivacyCharts,
        sidebarCollapsed: state.sidebarCollapsed,
        idleTimeoutMinutes: state.idleTimeoutMinutes,
        dashboardOrder: sanitizeWidgetIds(state.dashboardOrder),
        hiddenDashboardWidgets: sanitizeWidgetIds(state.hiddenDashboardWidgets),
      }),
    },
  ),
);
