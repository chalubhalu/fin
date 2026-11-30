import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { ViewScope } from '../types/api';

/**
 * SEC-08: Strictly non-sensitive UI preferences ONLY.
 * Zero tokens, credentials, account numbers, balances, or PII may be stored here.
 */
interface UiPreferencesState {
  theme: 'light' | 'dark';
  privacyMode: boolean;
  strictPrivacyCharts: boolean;
  sidebarCollapsed: boolean;
  idleTimeoutMinutes: number;
  scope: ViewScope;
  cashflowFocusSection: 'income' | 'fixed' | 'everyday' | 'sporadic' | null;
  cashflowFocusTab: 'model' | 'flex' | 'bars' | 'sankey' | null;
  focusDocumentId: string | null;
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
  setFocusDocumentId: (docId: string | null) => void;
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
      focusDocumentId: null,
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
      setFocusDocumentId: (focusDocumentId) => set({ focusDocumentId }),
    }),
    {
      name: 'fin-ui-prefs',
      partialize: (state) => ({
        theme: state.theme,
        privacyMode: state.privacyMode,
        strictPrivacyCharts: state.strictPrivacyCharts,
        sidebarCollapsed: state.sidebarCollapsed,
        idleTimeoutMinutes: state.idleTimeoutMinutes,
      }),
    },
  ),
);
