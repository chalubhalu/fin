import { useEffect, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeftRight,
  Calculator,
  CalendarDays,
  CheckSquare,
  Compass,
  Eye,
  FileText,
  Landmark,
  LayoutDashboard,
  Lock,
  Moon,
  PieChart,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  Wallet,
} from 'lucide-react';
import type { NavRoute } from '../layout/AppShell';
import type { AccountDTO } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';

export interface CommandPaletteItem {
  id: string;
  label: string;
  section: 'Workspaces' | 'Taxes' | 'Accounts' | 'Actions';
  keywords: string;
  icon: typeof LayoutDashboard;
  shortcut?: string;
  onSelect: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onNavigate: (route: NavRoute) => void;
  onSelectTaxYear?: (year: number) => void;
  onSelectAccount?: (accountId: string) => void;
  onLockVault: () => void;
}

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  onSelectTaxYear,
  onSelectAccount,
  onLockVault,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const queryClient = useQueryClient();

  const scope = useUiStore((s) => s.scope);
  const togglePrivacyMode = useUiStore((s) => s.togglePrivacyMode);
  const toggleTheme = useUiStore((s) => s.toggleTheme);

  const cachedAccounts = useMemo(() => {
    const data = queryClient.getQueryData<{ accounts?: AccountDTO[] }>(['accounts', scope]);
    return data?.accounts ?? [];
  }, [queryClient, scope, open]);

  const items = useMemo<CommandPaletteItem[]>(() => {
    const go = (route: NavRoute) => {
      onNavigate(route);
      onClose();
    };

    const workspaceItems: CommandPaletteItem[] = [
      { id: 'ws-overview', label: 'Overview', section: 'Workspaces', keywords: 'dashboard home net worth', icon: LayoutDashboard, onSelect: () => go('overview') },
      { id: 'ws-accounts', label: 'Accounts', section: 'Workspaces', keywords: 'banks sync connections institutions', icon: Wallet, onSelect: () => go('accounts') },
      { id: 'ws-portfolio', label: 'Portfolio', section: 'Workspaces', keywords: 'holdings investments etf stocks allocation', icon: PieChart, onSelect: () => go('portfolio') },
      { id: 'ws-cashflow', label: 'Cashflow', section: 'Workspaces', keywords: 'sankey budget income spending modeler', icon: Landmark, onSelect: () => go('cashflow') },
      { id: 'ws-transactions', label: 'Cashflow → Transactions', section: 'Workspaces', keywords: 'transactions ledger rules categories', icon: ArrowLeftRight, onSelect: () => go('transactions') },
      { id: 'ws-calendar', label: 'Cashflow → Calendar', section: 'Workspaces', keywords: 'calendar events bills schedule', icon: CalendarDays, onSelect: () => go('calendar') },
      { id: 'ws-tax', label: 'Taxes', section: 'Workspaces', keywords: 'tax 1040 540 paystubs safe harbor', icon: Calculator, onSelect: () => go('tax') },
      { id: 'ws-plan', label: 'Plan → Forecast & Goals', section: 'Workspaces', keywords: 'forecast net worth milestones goals estate', icon: TrendingUp, onSelect: () => go('forecast') },
      { id: 'ws-strategies', label: 'Plan → Strategies', section: 'Workspaces', keywords: 'strategies wealth tax optimization', icon: Compass, onSelect: () => go('strategies') },
      { id: 'ws-credit', label: 'Plan → Credit Rating', section: 'Workspaces', keywords: 'credit score experian equifax transunion', icon: ShieldCheck, onSelect: () => go('credit') },
      { id: 'ws-advisor', label: 'Plan → Advisor', section: 'Workspaces', keywords: 'advisor recommendations health score', icon: Sparkles, onSelect: () => go('advisor') },
      { id: 'ws-vault', label: 'Vault · Ask Vault & Documents', section: 'Workspaces', keywords: 'vault documents pdf statements ask rag search', icon: FileText, onSelect: () => go('documents') },
      { id: 'ws-checklist', label: 'Checklist', section: 'Workspaces', keywords: 'todo tasks checklist actions', icon: CheckSquare, onSelect: () => go('checklist') },
      { id: 'ws-household', label: 'Household', section: 'Workspaces', keywords: 'members partner dependents profile', icon: Users, onSelect: () => go('household') },
      { id: 'ws-settings', label: 'Settings', section: 'Workspaces', keywords: 'settings privacy egress daemon backup audit', icon: Settings, onSelect: () => go('settings') },
    ];

    const taxItems: CommandPaletteItem[] = [2025, 2026].map((yr) => ({
      id: `tax-${yr}`,
      label: `Taxes · ${yr}`,
      section: 'Taxes',
      keywords: `tax ${yr} filed return estimate`,
      icon: Calculator,
      onSelect: () => {
        if (onSelectTaxYear) {
          onSelectTaxYear(yr);
        } else {
          onNavigate('tax');
        }
        onClose();
      },
    }));

    const accountItems: CommandPaletteItem[] = cachedAccounts.map((acct) => ({
      id: `acct-${acct.id}`,
      label: `${acct.name}${acct.institution_display_name ? ` · ${acct.institution_display_name}` : ''}`,
      section: 'Accounts',
      keywords: `account ${acct.name} ${acct.institution_display_name ?? ''} ${acct.account_class}`,
      icon: Wallet,
      onSelect: () => {
        if (onSelectAccount) {
          onSelectAccount(acct.id);
        } else {
          onNavigate('accounts');
        }
        onClose();
      },
    }));

    const actionItems: CommandPaletteItem[] = [
      {
        id: 'act-privacy',
        label: 'Toggle Privacy Mode',
        section: 'Actions',
        keywords: 'privacy mask hide amounts',
        icon: Eye,
        shortcut: '⌘⇧P',
        onSelect: () => {
          togglePrivacyMode();
          onClose();
        },
      },
      {
        id: 'act-theme',
        label: 'Toggle Dark/Light Theme',
        section: 'Actions',
        keywords: 'theme dark light mode appearance',
        icon: Moon,
        onSelect: () => {
          toggleTheme();
          onClose();
        },
      },
      {
        id: 'act-lock',
        label: 'Lock Vault',
        section: 'Actions',
        keywords: 'lock vault security sign out',
        icon: Lock,
        shortcut: '⌘⇧L',
        onSelect: () => {
          onClose();
          onLockVault();
        },
      },
    ];

    return [...workspaceItems, ...taxItems, ...accountItems, ...actionItems];
  }, [
    cachedAccounts,
    onClose,
    onLockVault,
    onNavigate,
    onSelectAccount,
    onSelectTaxYear,
    togglePrivacyMode,
    toggleTheme,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.keywords.toLowerCase().includes(q) ||
        item.section.toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setQuery('');
      setSelectedIndex(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  useEffect(() => {
    if (selectedIndex >= filtered.length) {
      setSelectedIndex(Math.max(0, filtered.length - 1));
    }
  }, [filtered.length, selectedIndex]);

  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      onClose();
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((idx) => (idx + 1) % filtered.length);
      }
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((idx) => (idx - 1 + filtered.length) % filtered.length);
      }
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      const target = filtered[selectedIndex];
      if (target) {
        target.onSelect();
      }
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 pt-20 px-4"
      role="dialog"
      aria-modal="true"
      aria-label="Command Palette"
      data-testid="command-palette"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-[14px] border overflow-hidden"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-strong)',
          boxShadow: 'var(--shadow-popover)',
        }}
        onClick={(e) => e.stopPropagation()}
        onKeyDown={handleKeyDown}
      >
        <div
          className="flex items-center gap-2.5 px-4 py-3 border-b"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <Search className="h-4 w-4 shrink-0" style={{ color: 'var(--text-muted)' }} />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            placeholder="Jump to workspace, tax year, account, or action…"
            aria-label="Command search"
            data-testid="command-palette-input"
            className="w-full bg-transparent text-sm outline-none"
            style={{ color: 'var(--text-primary)' }}
          />
          <kbd
            className="rounded border px-1.5 py-0.5 text-[10px] font-mono-ticker shrink-0"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
          >
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2 space-y-0.5" role="listbox">
          {filtered.length === 0 ? (
            <div className="px-3 py-6 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
              No matching workspaces, accounts, or actions.
            </div>
          ) : (
            filtered.map((item, idx) => {
              const Icon = item.icon;
              const active = idx === selectedIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={active}
                  data-testid={`command-item-${item.id}`}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  onClick={item.onSelect}
                  className="w-full flex items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-xs cursor-pointer transition-colors"
                  style={
                    active
                      ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                      : { color: 'var(--text-primary)' }
                  }
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="font-medium truncate">{item.label}</span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-[10px]" style={{ color: 'var(--text-muted)' }}>
                      {item.section}
                    </span>
                    {item.shortcut && (
                      <kbd
                        className="rounded border px-1 py-0.5 text-[10px] font-mono-ticker"
                        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
                      >
                        {item.shortcut}
                      </kbd>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
