import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Calculator, Eye, History, Lock, Pencil, RefreshCw, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { DatePicker } from '../../components/ui/DatePicker';
import {
  AccountsListResponseSchema,
  AccountDTOSchema,
  AccountSnapshotsResponseSchema,
  ConnectionsListResponseSchema,
  RealtimeNetWorthSchema,
  SyncRunResponseSchema,
  type AccountDTO,
  type ConnectionDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { MemberAvatar, OverlappingAvatars } from '../../components/ui/MemberAvatar';
import { SyncHealthBadge } from '../../components/ui/SyncHealthBadge';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import {
  formatMinorToInputString,
  formatRelativeTime,
  parseAmountToMinor,
} from '../../lib/money';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { LoanAmortizationModal } from './LoanAmortizationModal';
import { PlaidConnectModal } from './PlaidConnectModal';
import { WatchFolderInbox } from './WatchFolderInbox';

const CURRENCIES = ['USD', 'CAD', 'EUR', 'GBP', 'INR', 'JPY', 'CHF', 'AUD'] as const;

const INVESTMENT_INSTITUTION_IDS = new Set([
  'schwab',
  'vanguard',
  'my529',
  'fidelity',
  'robinhood_brokerage',
  'etrade',
  'morgan_stanley',
  'wealthfront',
  'betterment',
  'healthequity',
]);

function isNonOAuth2faConnection(conn: ConnectionDTO): boolean {
  const inst = conn.institution_id.toLowerCase();
  const name = conn.display_name.toLowerCase();
  return (
    inst === 'my529' ||
    name.includes('my529') ||
    name.includes('utah educational') ||
    name.includes('uesp')
  );
}

export function AccountsPage({
  currentUserId,
  onOpenAdd,
  focusAccountId = null,
}: {
  currentUserId: string;
  onOpenAdd: () => void;
  focusAccountId?: string | null;
}) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();

  const [editingAcct, setEditingAcct] = useState<AccountDTO | null>(null);
  const [editName, setEditName] = useState('');
  const [editInstId, setEditInstId] = useState('chase');
  const [editCustomInst, setEditCustomInst] = useState('');
  const [editClass, setEditClass] = useState('depository');
  const [editCurrency, setEditCurrency] = useState('USD');
  const [editBalanceInput, setEditBalanceInput] = useState('');
  const [editVisibility, setEditVisibility] = useState<'household' | 'private'>('household');
  const [editOwnership, setEditOwnership] = useState<'individual' | 'shared'>('individual');
  const [editError, setEditError] = useState<string | null>(null);

  const [confirmDeleteAcct, setConfirmDeleteAcct] = useState<AccountDTO | null>(null);
  const [ownerFilter, setOwnerFilter] = useState<string>('all');
  const [plaidOpen, setPlaidOpen] = useState(false);
  const [plaidReauthConnId, setPlaidReauthConnId] = useState<string | null>(null);
  const [plaidRemapConnId, setPlaidRemapConnId] = useState<string | null>(null);
  const [confirmPermanentDeleteConnId, setConfirmPermanentDeleteConnId] = useState<string | null>(null);
  const [historyAcct, setHistoryAcct] = useState<AccountDTO | null>(null);
  const [amortAcct, setAmortAcct] = useState<AccountDTO | null>(null);
  const [snapDateInput, setSnapDateInput] = useState(() => new Date().toISOString().slice(0, 10));
  const [snapBalInput, setSnapBalInput] = useState('');
  const [snapError, setSnapError] = useState<string | null>(null);
  const [syncingAll, setSyncingAll] = useState(false);

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const connectionsQuery = useQuery({
    queryKey: ['connections'],
    queryFn: () =>
      apiRequest('/api/v1/connections', { schema: ConnectionsListResponseSchema }),
  });

  const realtimeNwQuery = useQuery({
    queryKey: ['net-worth', 'realtime', scope],
    queryFn: () =>
      apiRequest(`/api/v1/net-worth/realtime?scope=${scope}`, {
        schema: RealtimeNetWorthSchema,
      }),
  });

  const acctSnapshotsQuery = useQuery({
    queryKey: ['account-snapshots', historyAcct?.id],
    queryFn: () =>
      apiRequest(`/api/v1/accounts/${historyAcct!.id}/snapshots`, {
        schema: AccountSnapshotsResponseSchema,
      }),
    enabled: !!historyAcct,
  });

  const createAcctSnapshot = useMutation({
    mutationFn: ({ accountId, body }: { accountId: string; body: { snapshot_date: string; balance_minor: number } }) =>
      apiRequest(`/api/v1/accounts/${accountId}/snapshots`, { method: 'POST', body }),
    onSuccess: () => {
      setSnapBalInput('');
      setSnapError(null);
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['account-snapshots'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    },
    onError: (err) => setSnapError(err instanceof ApiError ? err.message : 'Failed to log snapshot.'),
  });

  const invalidateFinance = () => {
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    void queryClient.invalidateQueries({ queryKey: ['holdings'] });
    void queryClient.invalidateQueries({ queryKey: ['budgets'] });
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
  };

  const patchAccount = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      apiRequest(`/api/v1/accounts/${id}`, {
        method: 'PATCH',
        body,
        schema: AccountDTOSchema,
      }),
    onSuccess: () => {
      invalidateFinance();
      setEditingAcct(null);
      setEditError(null);
    },
    onError: (err) => {
      setEditError(err instanceof ApiError ? err.message : 'Failed to update account.');
    },
  });

  const deleteAccount = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/accounts/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      invalidateFinance();
      setConfirmDeleteAcct(null);
    },
  });

  const syncConnection = useMutation({
    mutationFn: (connectionId: string) =>
      apiRequest(`/api/v1/connections/${connectionId}/sync`, {
        method: 'POST',
        schema: SyncRunResponseSchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['connections'] });
      invalidateFinance();
    },
  });

  const reauthConnection = useMutation({
    mutationFn: (connectionId: string) =>
      apiRequest(`/api/v1/connections/${connectionId}/reauth`, { method: 'POST' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['connections'] });
    },
  });

  const switchToStatement = useMutation({
    mutationFn: (connectionId: string) =>
      apiRequest(`/api/v1/connections/${connectionId}/switch-to-statement`, { method: 'POST' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['connections'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      invalidateFinance();
    },
  });

  const deleteConnection = useMutation({
    mutationFn: (connectionId: string) =>
      apiRequest(`/api/v1/connections/${connectionId}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['connections'] });
    },
  });

  const permanentDeleteConnection = useMutation({
    mutationFn: (connectionId: string) =>
      apiRequest(`/api/v1/connections/${connectionId}?permanent=true`, { method: 'DELETE' }),
    onSuccess: () => {
      setConfirmPermanentDeleteConnId(null);
      void queryClient.invalidateQueries({ queryKey: ['connections'] });
      void queryClient.invalidateQueries({ queryKey: ['plaid', 'config'] });
    },
  });

  const openEditModal = (acct: AccountDTO) => {
    setEditingAcct(acct);
    setEditName(acct.name);
    setEditInstId(acct.institution_id ?? 'custom');
    setEditCustomInst(acct.custom_institution_name ?? '');
    setEditClass(acct.account_class);
    setEditCurrency(acct.currency);
    setEditBalanceInput(
      formatCurrencyInputDisplay(
        formatMinorToInputString(acct.current_balance_minor, acct.currency),
        acct.currency,
      ),
    );
    setEditVisibility(acct.visibility);
    setEditOwnership(acct.ownership_scope);
    setEditError(null);
  };

  const handleSaveEdit = (e: FormEvent) => {
    e.preventDefault();
    if (!editingAcct) return;
    setEditError(null);

    const raw = editBalanceInput.trim() === '' ? '0' : editBalanceInput;
    const minor = parseAmountToMinor(raw, editCurrency);
    if (minor === null) {
      setEditError('Enter a valid numeric balance.');
      return;
    }
    if (editInstId === 'custom' && !editCustomInst.trim()) {
      setEditError('Enter the custom institution name.');
      return;
    }

    patchAccount.mutate({
      id: editingAcct.id,
      body: {
        name: editName.trim(),
        institution_id: editInstId,
        ...(editInstId === 'custom'
          ? { custom_institution_name: editCustomInst.trim() }
          : { custom_institution_name: null }),
        account_class: editClass,
        is_liability: editClass === 'credit' || editClass === 'loan',
        currency: editCurrency,
        current_balance_minor: minor,
        visibility: editOwnership === 'shared' ? 'household' : editVisibility,
        ownership_scope: editOwnership,
      },
    });
  };

  const allAccounts = accountsQuery.data?.accounts ?? [];
  const uniqueOwners = Array.from(
    new Map(
      allAccounts
        .filter((a) => a.ownership_scope !== 'shared' && a.owner_display_name)
        .map((a) => [a.owner_user_id, a.owner_display_name ?? 'Owner']),
    ).entries(),
  );
  const hasJoint = allAccounts.some((a) => a.ownership_scope === 'shared');
  const accounts = allAccounts.filter((a) => {
    if (ownerFilter === 'all') return true;
    if (ownerFilter === 'joint') return a.ownership_scope === 'shared';
    return a.ownership_scope !== 'shared' && a.owner_user_id === ownerFilter;
  });
  const connections = connectionsQuery.data?.connections ?? [];
  const pricingByAccountId = new Map(
    (realtimeNwQuery.data?.accounts ?? []).map((a) => [a.account_id, a]),
  );
  const inputCls =
    'w-full rounded-lg border px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400';

  return (
    <div className="space-y-6">
      {/* Real-Time Statement Watch-Folder Inbox (v0.11.0) */}
      <WatchFolderInbox accounts={allAccounts} />

      {/* Institution Connections (Owner-Scoped per SEC-26) */}
      {(() => {
        const activeConnections = connections.filter((c) => c.status !== 'archived');
        const archivedPlaidConnections = connections.filter(
          (c) => c.status === 'archived' && c.connector_type === 'plaid',
        );
        return (
          <>
            {activeConnections.length > 0 && (
              <section className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold">Your Institution Connections</h2>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    data-testid="sync-all-connections-btn"
                    loading={syncingAll}
                    onClick={async () => {
                      setSyncingAll(true);
                      try {
                        for (const c of activeConnections.filter(
                          (conn) =>
                            conn.status !== 'needs_reauth' &&
                            conn.status !== 'error' &&
                            !isNonOAuth2faConnection(conn),
                        )) {
                          try {
                            await apiRequest(`/api/v1/connections/${c.id}/sync?batch=true`, {
                              method: 'POST',
                              schema: SyncRunResponseSchema,
                            });
                          } catch {
                            // Continue syncing remaining connections
                          }
                        }
                      } finally {
                        setSyncingAll(false);
                        void queryClient.invalidateQueries({ queryKey: ['connections'] });
                        invalidateFinance();
                      }
                    }}
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${syncingAll ? 'animate-spin' : ''}`} />
                    <span>{syncingAll ? 'Syncing All…' : 'Sync All'}</span>
                  </Button>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {activeConnections.map((conn) => {
                    const isPlaid = conn.connector_type === 'plaid';
                    const msgLower = (conn.status_message ?? '').toLowerCase();
                    const hasAuthErrorMsg =
                      msgLower.includes('login') ||
                      msgLower.includes('update mode') ||
                      msgLower.includes('mfa') ||
                      msgLower.includes('item_login_required');
                    const needsReauth =
                      conn.status === 'needs_reauth' ||
                      conn.status === 'circuit_open' ||
                      conn.status === 'rate_limited' ||
                      (conn.status === 'error' && (isPlaid || hasAuthErrorMsg));
                    const showSwitchToStatementBtn =
                      isPlaid &&
                      (isNonOAuth2faConnection(conn) ||
                        conn.status === 'error' ||
                        conn.status === 'needs_reauth');
                    const isPlaidInvestment =
                      isPlaid && INVESTMENT_INSTITUTION_IDS.has(conn.institution_id);
                    const hasSyncedHoldings = /\(\d+\s+holdings\b/i.test(
                      conn.status_message ?? '',
                    );
                    const holdingsUnsupported =
                      msgLower.includes('not supported') ||
                      msgLower.includes('no holdings reported');
                    const backendRequestedHoldings =
                      isPlaid &&
                      msgLower.includes('holdings') &&
                      (msgLower.includes('grant') || msgLower.includes('re-auth'));
                    const needsHoldingsConsent =
                      !holdingsUnsupported &&
                      (backendRequestedHoldings ||
                        (isPlaidInvestment && !hasSyncedHoldings && !conn.last_synced_at));
                    const showUpdateModeBtn = needsReauth || needsHoldingsConsent;
                    return (
                      <div
                        key={conn.id}
                        className="rounded-[14px] border p-4 flex flex-col gap-2.5"
                        style={{
                          backgroundColor: 'var(--bg-surface)',
                          borderColor: needsReauth ? 'var(--status-stale)' : 'var(--border-subtle)',
                        }}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <InstitutionBadge
                              institutionId={conn.institution_id}
                              customName={conn.display_name}
                              logoDataUrl={conn.logo_data_url}
                            />
                            <div className="min-w-0">
                              <div className="flex items-center gap-2 flex-wrap">
                                <span className="font-medium text-sm truncate">{conn.display_name}</span>
                                <span
                                  className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                                  style={{
                                    backgroundColor: needsReauth
                                      ? 'var(--status-stale-bg)'
                                      : conn.status === 'error'
                                        ? 'var(--status-error-bg)'
                                        : 'var(--status-fresh-bg)',
                                    color: needsReauth
                                      ? 'var(--status-stale)'
                                      : conn.status === 'error'
                                        ? 'var(--status-error)'
                                        : 'var(--status-fresh)',
                                  }}
                                >
                                  {conn.status === 'needs_reauth'
                                    ? 'Re-auth needed'
                                    : conn.status === 'rate_limited'
                                      ? 'Rate limited'
                                      : conn.status === 'circuit_open'
                                        ? 'Circuit open'
                                        : conn.status}
                                </span>
                              </div>
                              <div className="text-xs flex items-center gap-2" style={{ color: 'var(--text-muted)' }}>
                                <span className="capitalize">{conn.connector_type.replace('_', ' ')}</span>
                                <span>· {formatRelativeTime(conn.last_synced_at)}</span>
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-1.5 shrink-0">
                            <button
                              type="button"
                              onClick={() => syncConnection.mutate(conn.id)}
                              disabled={syncConnection.isPending}
                              aria-label={`Sync ${conn.display_name}`}
                              title="Sync now"
                              className="p-2 rounded-lg border cursor-pointer"
                              style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                            >
                              <RefreshCw
                                className={`h-3.5 w-3.5 ${syncConnection.isPending ? 'animate-spin' : ''}`}
                              />
                            </button>
                            {isPlaid && (
                              <button
                                type="button"
                                onClick={() => {
                                  setPlaidReauthConnId(null);
                                  setPlaidRemapConnId(conn.id);
                                  setPlaidOpen(true);
                                }}
                                className="rounded-lg border px-2 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer"
                                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                              >
                                Re-map
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => deleteConnection.mutate(conn.id)}
                              aria-label={isPlaid ? `Archive ${conn.display_name}` : `Disconnect ${conn.display_name}`}
                              title={
                                isPlaid
                                  ? 'Archives connection while safely preserving your Plaid token'
                                  : 'Disconnect'
                              }
                              className={
                                isPlaid
                                  ? 'rounded-lg border px-2 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer'
                                  : 'p-2 rounded-lg border cursor-pointer'
                              }
                              style={{
                                borderColor: 'var(--border-subtle)',
                                color: isPlaid ? 'var(--text-secondary)' : 'var(--status-error)',
                              }}
                            >
                              {isPlaid ? 'Archive' : <Trash2 className="h-3.5 w-3.5" />}
                            </button>
                          </div>
                        </div>
                        {conn.status_message && (
                          <div
                            data-testid={`conn-status-msg-${conn.id}`}
                            className={
                              needsReauth || conn.status === 'error'
                                ? 'rounded-lg px-3 py-2 text-xs leading-relaxed whitespace-normal break-words'
                                : 'text-xs leading-relaxed whitespace-normal break-words'
                            }
                            style={
                              needsReauth
                                ? {
                                    backgroundColor: 'var(--status-stale-bg)',
                                    color: 'var(--status-stale)',
                                  }
                                : conn.status === 'error'
                                  ? {
                                      backgroundColor: 'var(--status-error-bg)',
                                      color: 'var(--status-error)',
                                    }
                                  : { color: 'var(--text-secondary)' }
                            }
                          >
                            {conn.status_message}
                          </div>
                        )}
                        {(showUpdateModeBtn || showSwitchToStatementBtn) && (
                          <div
                            data-testid={`conn-actions-${conn.id}`}
                            className="flex flex-wrap items-center gap-2 pt-1"
                          >
                            {showUpdateModeBtn && (
                              <button
                                type="button"
                                data-testid={`reauth-conn-${conn.id}`}
                                onClick={() => {
                                  if (isPlaid) {
                                    setPlaidRemapConnId(null);
                                    setPlaidReauthConnId(conn.id);
                                    setPlaidOpen(true);
                                  } else {
                                    reauthConnection.mutate(conn.id);
                                  }
                                }}
                                className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer"
                                style={{
                                  backgroundColor: 'var(--status-stale-bg)',
                                  color: 'var(--status-stale)',
                                }}
                              >
                                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                                <span>
                                  {needsHoldingsConsent
                                    ? 'Grant Holdings'
                                    : isPlaid
                                      ? 'Re-auth (Plaid)'
                                      : 'Re-auth'}
                                </span>
                              </button>
                            )}
                            {showSwitchToStatementBtn && (
                              <button
                                type="button"
                                data-testid={`switch-statement-${conn.id}`}
                                disabled={switchToStatement.isPending}
                                onClick={() => switchToStatement.mutate(conn.id)}
                                title="Switch to statement & bank-transfer tracking without losing balances or history"
                                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap cursor-pointer"
                                style={{
                                  borderColor: 'var(--border-subtle)',
                                  backgroundColor: 'var(--bg-surface-subtle)',
                                  color: 'var(--text-primary)',
                                }}
                              >
                                <span>Switch to Statement Mode</span>
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {archivedPlaidConnections.length > 0 && (
              <section className="space-y-2" data-testid="archived-plaid-connections">
                <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                  Archived Plaid Connections (Tokens Preserved)
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {archivedPlaidConnections.map((conn) => {
                    const isConfirming = confirmPermanentDeleteConnId === conn.id;
                    return (
                      <div
                        key={conn.id}
                        className="rounded-[14px] border p-3.5 flex flex-wrap items-center justify-between gap-3"
                        style={{
                          backgroundColor: 'var(--bg-surface-subtle)',
                          borderColor: 'var(--border-subtle)',
                        }}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <InstitutionBadge
                            institutionId={conn.institution_id}
                            customName={conn.display_name}
                            logoDataUrl={conn.logo_data_url}
                          />
                          <div className="min-w-0">
                            <div className="text-sm font-medium truncate">{conn.display_name}</div>
                            <div className="text-[11px] truncate" style={{ color: 'var(--text-muted)' }}>
                              {conn.status_message || 'Archived (Plaid token safely preserved for reuse)'}
                            </div>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            data-testid={`restore-remap-${conn.id}`}
                            onClick={() => {
                              setPlaidReauthConnId(null);
                              setPlaidRemapConnId(conn.id);
                              setPlaidOpen(true);
                            }}
                          >
                            Restore &amp; Re-map
                          </Button>
                          {isConfirming ? (
                            <>
                              <button
                                type="button"
                                data-testid={`confirm-permanent-delete-${conn.id}`}
                                disabled={permanentDeleteConnection.isPending}
                                onClick={() => permanentDeleteConnection.mutate(conn.id)}
                                className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white cursor-pointer"
                                style={{ backgroundColor: 'var(--status-error)' }}
                              >
                                {permanentDeleteConnection.isPending ? 'Deleting…' : 'Confirm Delete'}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmPermanentDeleteConnId(null)}
                                className="rounded-lg border px-2 py-1.5 text-xs font-medium cursor-pointer"
                                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              data-testid={`permanent-delete-${conn.id}`}
                              title="Permanently purges the saved Plaid token from your vault"
                              onClick={() => setConfirmPermanentDeleteConnId(conn.id)}
                              className="rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer"
                              style={{ borderColor: 'var(--border-subtle)', color: 'var(--status-error)' }}
                            >
                              Delete Permanently
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}
          </>
        );
      })()}

      {/* Accounts Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold">Accounts</h2>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Showing {accounts.length} account(s) in <span className="capitalize font-medium">{scope}</span> scope
            {scope !== 'household' && ' (Joint accounts appear in Household view only)'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            data-testid="connect-plaid-btn"
            onClick={() => {
              setPlaidReauthConnId(null);
              setPlaidOpen(true);
            }}
          >
            Connect via Plaid
          </Button>
          <button
            type="button"
            onClick={onOpenAdd}
            className="rounded-[10px] px-3.5 py-2 text-xs font-semibold text-white cursor-pointer"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            + Add / Connect
          </button>
        </div>
      </div>

      {/* Owner Filter Pills (v0.10.0) */}
      {(uniqueOwners.length > 1 || hasJoint) && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs" data-testid="accounts-owner-filter">
          <button
            type="button"
            onClick={() => setOwnerFilter('all')}
            className="rounded-full px-3 py-1 font-medium cursor-pointer"
            style={
              ownerFilter === 'all'
                ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                : { color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }
            }
          >
            All ({allAccounts.length})
          </button>
          {uniqueOwners.map(([uid, name]) => (
            <button
              key={uid}
              type="button"
              onClick={() => setOwnerFilter(uid)}
              className="rounded-full px-3 py-1 font-medium cursor-pointer"
              style={
                ownerFilter === uid
                  ? { backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }
                  : { color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }
              }
            >
              {name}
            </button>
          ))}
          {hasJoint && (
            <button
              type="button"
              onClick={() => setOwnerFilter('joint')}
              className="rounded-full px-3 py-1 font-medium cursor-pointer"
              style={
                ownerFilter === 'joint'
                  ? { backgroundColor: 'var(--scope-household-bg)', color: 'var(--scope-household)' }
                  : { color: 'var(--text-secondary)', backgroundColor: 'var(--bg-surface-subtle)' }
              }
            >
              Joint
            </button>
          )}
        </div>
      )}

      {accounts.length === 0 ? (
        <div
          className="rounded-[14px] border p-8 text-center space-y-3"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <p className="text-sm font-medium">No accounts in this view yet</p>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Connect Stanford FCU, Robinhood, Schwab, Vanguard, my529, HealthEquity, Chase, or any custom provider.
          </p>
        </div>
      ) : (
        <div
          className="rounded-[14px] border divide-y"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-subtle)',
            boxShadow: 'var(--shadow-card)',
          }}
        >
          {accounts.map((acct) => {
            const isJoint = acct.ownership_scope === 'shared';
            const isOwner = acct.owner_user_id === currentUserId;
            const isFocused = focusAccountId === acct.id;

            return (
              <div
                key={acct.id}
                data-focused={isFocused ? 'true' : undefined}
                className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition-colors"
                style={isFocused ? { backgroundColor: 'var(--brand-subtle)' } : undefined}
              >
                <div className="flex items-center gap-3 min-w-0">
                  <InstitutionBadge
                    institutionId={acct.institution_id}
                    customName={acct.custom_institution_name}
                    accountName={acct.name}
                    accountClass={acct.account_class}
                    logoDataUrl={acct.logo_data_url}
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium text-sm truncate">{acct.name}</span>
                      {acct.institution_display_name && (
                        <span className="text-xs" style={{ color: 'var(--text-muted)' }}>
                          · {acct.institution_display_name}
                        </span>
                      )}
                      {acct.mask_last4 && (
                        <span className="text-xs" style={{ color: 'var(--text-muted)' }}>
                          <SensitiveValue kind="mask" maskLast4={acct.mask_last4} />
                        </span>
                      )}
                      {acct.currency !== 'USD' && (
                        <span
                          className="rounded px-1.5 py-0.5 text-[10px] font-medium"
                          style={{
                            backgroundColor: 'var(--bg-surface-subtle)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          {acct.currency}
                        </span>
                      )}
                      {isJoint ? (
                        <span
                          className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium"
                          style={{
                            backgroundColor: 'var(--scope-household-bg)',
                            color: 'var(--scope-household)',
                          }}
                        >
                          {acct.shared_owners && acct.shared_owners.length > 0 && (
                            <OverlappingAvatars owners={acct.shared_owners} />
                          )}
                          <span>
                            Joint
                            {acct.shared_owners && acct.shared_owners.length > 0
                              ? ` · ${acct.shared_owners.map((o) => o.display_name).join(' & ')}`
                              : ''}
                          </span>
                        </span>
                      ) : (
                        acct.owner_display_name && (
                          <span
                            className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium"
                            style={{
                              backgroundColor: 'var(--bg-surface-subtle)',
                              color: 'var(--text-secondary)',
                            }}
                          >
                            <MemberAvatar
                              displayName={acct.owner_display_name}
                              avatarDataUrl={acct.owner_avatar_data_url}
                              avatarColor={acct.owner_avatar_color}
                              size="xs"
                            />
                            <span>{acct.owner_display_name}</span>
                          </span>
                        )
                      )}
                    </div>
                    <div className="mt-1 flex items-center gap-2 flex-wrap">
                      <SyncHealthBadge health={acct.sync_health} lastSyncedAt={acct.last_synced_at} />
                      {(() => {
                        const isInvAcct =
                          acct.account_class === 'investment' ||
                          acct.account_class === 'retirement' ||
                          acct.account_subtype === '529' ||
                          acct.account_subtype === 'hsa';
                        const pricing = pricingByAccountId.get(acct.id);
                        if (!isInvAcct || !pricing) return null;
                        if (pricing.pricing_mode === 'live_holdings') {
                          return (
                            <span
                              data-testid={`pricing-badge-${acct.id}`}
                              className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--fin-gain-bg)',
                                color: 'var(--fin-gain)',
                              }}
                            >
                              Live Priced
                            </span>
                          );
                        }
                        if (pricing.pricing_mode === 'constant_untracked') {
                          return (
                            <span
                              data-testid={`pricing-badge-${acct.id}`}
                              title={pricing.pricing_note ?? 'Holdings unknown — assumed constant'}
                              className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                              style={{
                                backgroundColor: 'var(--status-stale-bg)',
                                color: 'var(--status-stale)',
                              }}
                            >
                              Constant Value (Holdings Unknown)
                            </span>
                          );
                        }
                        return null;
                      })()}
                      {isOwner ? (
                        <>
                          {acct.ownership_scope !== 'shared' && (
                            <button
                              type="button"
                              onClick={() =>
                                patchAccount.mutate({
                                  id: acct.id,
                                  body: {
                                    visibility:
                                      acct.visibility === 'private' ? 'household' : 'private',
                                  },
                                })
                              }
                              className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium border cursor-pointer"
                              style={{
                                borderColor: 'var(--border-subtle)',
                                color: 'var(--text-secondary)',
                              }}
                            >
                              {acct.visibility === 'private' ? (
                                <Lock className="h-3 w-3" />
                              ) : (
                                <Eye className="h-3 w-3" />
                              )}
                              <span className="capitalize">{acct.visibility}</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() =>
                              patchAccount.mutate({
                                id: acct.id,
                                body: {
                                  ownership_scope:
                                    acct.ownership_scope === 'shared' ? 'individual' : 'shared',
                                },
                              })
                            }
                            className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium border cursor-pointer"
                            style={{
                              borderColor: 'var(--border-subtle)',
                              color: 'var(--text-secondary)',
                            }}
                          >
                            <span>{acct.ownership_scope === 'shared' ? 'Joint' : 'Individual'}</span>
                          </button>
                        </>
                      ) : (
                        <span
                          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium border"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            color: 'var(--text-muted)',
                          }}
                        >
                          <Eye className="h-3 w-3" />
                          <span className="capitalize">{acct.visibility}</span>
                        </span>
                      )}
                    </div>
                    {acct.liability_detail && (
                      <div
                        data-testid={`liability-detail-${acct.id}`}
                        className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] tabular-nums"
                        style={{ color: 'var(--text-secondary)' }}
                      >
                        {acct.liability_detail.apr_bps != null && (
                          <span>{(acct.liability_detail.apr_bps / 100).toFixed(2)}% APR</span>
                        )}
                        {acct.liability_detail.minimum_payment_minor != null && (
                          <span>
                            Min{' '}
                            <SensitiveValue
                              kind="money"
                              currency={acct.currency}
                              amountMinor={acct.liability_detail.minimum_payment_minor}
                            />
                          </span>
                        )}
                        {acct.liability_detail.last_statement_balance_minor != null && (
                          <span>
                            Stmt{' '}
                            <SensitiveValue
                              kind="money"
                              currency={acct.currency}
                              amountMinor={acct.liability_detail.last_statement_balance_minor}
                            />
                          </span>
                        )}
                        {acct.liability_detail.next_payment_due_date && (
                          <span>Due {acct.liability_detail.next_payment_due_date}</span>
                        )}
                        {acct.liability_detail.ytd_interest_paid_minor != null &&
                          acct.liability_detail.ytd_interest_paid_minor > 0 && (
                            <span>
                              YTD Interest{' '}
                              <SensitiveValue
                                kind="money"
                                currency={acct.currency}
                                amountMinor={acct.liability_detail.ytd_interest_paid_minor}
                              />
                            </span>
                          )}
                        {acct.liability_detail.is_overdue && (
                          <span
                            className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                            style={{
                              backgroundColor: 'var(--status-error-bg)',
                              color: 'var(--status-error)',
                            }}
                          >
                            Overdue
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0 justify-end">
                  <div
                    className="text-base font-semibold"
                    style={{ color: acct.is_liability ? 'var(--fin-loss)' : 'var(--text-primary)' }}
                  >
                    <SensitiveValue
                      kind="money"
                      currency={acct.currency}
                      amountMinor={
                        acct.is_liability
                          ? -Math.abs(acct.current_balance_minor)
                          : acct.current_balance_minor
                      }
                    />
                  </div>
                  {(acct.is_liability || acct.account_class === 'loan') && (
                    <button
                      type="button"
                      data-testid="loan-amortization-btn"
                      data-account-id={acct.id}
                      aria-label={`Amortization & Payoff Simulator for ${acct.name}`}
                      onClick={() => setAmortAcct(acct)}
                      className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                      style={{
                        borderColor: 'var(--brand-primary)',
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      <Calculator className="h-3.5 w-3.5" />
                      <span>Amortization &amp; Payoff Simulator</span>
                    </button>
                  )}
                  <button
                    type="button"
                    data-testid={`history-account-${acct.id}`}
                    aria-label={`History for ${acct.name}`}
                    title="View & log historical balances"
                    onClick={() => {
                      setHistoryAcct(acct);
                      setSnapError(null);
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium cursor-pointer"
                    style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                  >
                    <History className="h-3.5 w-3.5" />
                    <span>History</span>
                  </button>
                  {isOwner && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        data-testid={`edit-account-${acct.id}`}
                        aria-label={`Edit ${acct.name}`}
                        onClick={() => openEditModal(acct)}
                        className="p-1.5 rounded-lg border cursor-pointer"
                        style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        data-testid={`delete-account-${acct.id}`}
                        aria-label={`Delete ${acct.name}`}
                        onClick={() => setConfirmDeleteAcct(acct)}
                        className="p-1.5 rounded-lg border cursor-pointer"
                        style={{ borderColor: 'var(--border-subtle)', color: 'var(--status-error)' }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Edit Account Modal */}
      {editingAcct && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Edit Account"
        >
          <div
            className="w-full max-w-lg rounded-[14px] border p-6 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Edit Account</h2>
              <button
                type="button"
                onClick={() => setEditingAcct(null)}
                aria-label="Close modal"
                className="p-1 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {editError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {editError}
              </div>
            )}

            <form onSubmit={handleSaveEdit} className="space-y-3">
              <TextInput
                label="Account Name"
                required
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
              />

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Select
                  label="Institution"
                  value={editInstId}
                  onChange={(e) => setEditInstId(e.target.value)}
                >
                  <option value="chase">Chase</option>
                  <option value="stanford_fcu">Stanford FCU</option>
                  <option value="robinhood_banking">Robinhood Banking</option>
                  <option value="robinhood_brokerage">Robinhood Brokerage</option>
                  <option value="schwab">Charles Schwab</option>
                  <option value="vanguard">Vanguard</option>
                  <option value="my529">my529</option>
                  <option value="healthequity">HealthEquity</option>
                  <option value="custom">Other / Custom</option>
                </Select>

                <Select
                  label="Account Class"
                  value={editClass}
                  onChange={(e) => setEditClass(e.target.value)}
                >
                  <option value="depository">Cash &amp; Banking</option>
                  <option value="credit">Credit Card</option>
                  <option value="investment">Taxable Brokerage</option>
                  <option value="retirement">Retirement (IRA / 401k)</option>
                  <option value="hsa">HSA</option>
                  <option value="529">529 Education</option>
                  <option value="crypto">Crypto</option>
                  <option value="loan">Loan / Liability</option>
                  <option value="real_asset">Real Asset</option>
                </Select>
              </div>

              {editInstId === 'custom' && (
                <TextInput
                  label="Custom Institution Name"
                  required
                  value={editCustomInst}
                  onChange={(e) => setEditCustomInst(e.target.value)}
                />
              )}

              <div className="grid grid-cols-3 gap-3">
                <Select
                  label="Currency"
                  value={editCurrency}
                  onChange={(e) => setEditCurrency(e.target.value)}
                >
                  {CURRENCIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
                <div className="col-span-2">
                  <CurrencyInput
                    label={`Current Balance (${editCurrency})`}
                    currency={editCurrency}
                    placeholder="0"
                    value={editBalanceInput}
                    onValueChange={setEditBalanceInput}
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 pt-1">
                <Select
                  label="Ownership"
                  value={editOwnership}
                  onChange={(e) => setEditOwnership(e.target.value as 'individual' | 'shared')}
                >
                  <option value="individual">Individual</option>
                  <option value="shared">Joint (Shared)</option>
                </Select>
                <Select
                  label="Visibility"
                  value={editOwnership === 'shared' ? 'household' : editVisibility}
                  disabled={editOwnership === 'shared'}
                  onChange={(e) => setEditVisibility(e.target.value as 'household' | 'private')}
                >
                  <option value="household">Household</option>
                  <option value="private">Private</option>
                </Select>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <Button variant="secondary" size="sm" onClick={() => setEditingAcct(null)}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  loading={patchAccount.isPending}
                  data-testid="save-account-edit-btn"
                >
                  Save Changes
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {confirmDeleteAcct && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Delete Account"
        >
          <div
            className="w-full max-w-sm rounded-[14px] border p-6 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <h2 className="text-base font-semibold">Delete Account?</h2>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Permanently remove <strong>{confirmDeleteAcct.name}</strong> and its balance history
              and transactions from your local vault?
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmDeleteAcct(null)}
                className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                Cancel
              </button>
              <button
                type="button"
                data-testid="confirm-delete-account-btn"
                disabled={deleteAccount.isPending}
                onClick={() => deleteAccount.mutate(confirmDeleteAcct.id)}
                className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
                style={{ backgroundColor: 'var(--status-error)' }}
              >
                {deleteAccount.isPending ? 'Deleting…' : 'Delete Account'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Account Historical States Modal (v2.1.0) */}
      {historyAcct && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Account Historical States"
          data-testid="account-history-modal"
        >
          <div
            className="w-full max-w-lg max-h-[85vh] flex flex-col rounded-[14px] border overflow-hidden"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div
              className="px-5 py-3.5 border-b flex items-center justify-between gap-3"
              style={{ borderColor: 'var(--border-subtle)' }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <History className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
                <div className="min-w-0">
                  <h3 className="text-sm font-semibold truncate">{historyAcct.name} — Historical States</h3>
                  <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                    Chronological balance snapshots &amp; statements
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setHistoryAcct(null)}
                aria-label="Close history modal"
                className="p-1.5 rounded-lg cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-4">
              {snapError && (
                <div
                  role="alert"
                  className="rounded-lg px-3 py-2 text-xs font-medium"
                  style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
                >
                  {snapError}
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setSnapError(null);
                  const balMinor = parseAmountToMinor(snapBalInput.trim() || '0', historyAcct.currency);
                  if (balMinor === null) {
                    setSnapError('Enter a valid numeric balance.');
                    return;
                  }
                  createAcctSnapshot.mutate({
                    accountId: historyAcct.id,
                    body: { snapshot_date: snapDateInput, balance_minor: balMinor },
                  });
                }}
                className="rounded-xl border p-3 space-y-2.5"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="text-xs font-semibold">Add Historical Balance Point</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[11px] font-medium mb-1" htmlFor="acct-snap-date">
                      Date
                    </label>
                    <DatePicker
                      id="acct-snap-date"
                      value={snapDateInput}
                      onChange={setSnapDateInput}
                      ariaLabel="Snapshot Date"
                      required
                      className="w-full"
                    />
                  </div>
                  <CurrencyInput
                    compact
                    label="Balance"
                    currency={historyAcct.currency}
                    placeholder="0"
                    value={snapBalInput}
                    onValueChange={setSnapBalInput}
                  />
                </div>
                <div className="flex justify-end">
                  <Button type="submit" variant="primary" size="sm" loading={createAcctSnapshot.isPending}>
                    Save Historical State
                  </Button>
                </div>
              </form>

              {acctSnapshotsQuery.isLoading ? (
                <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
                  Loading account history…
                </div>
              ) : (acctSnapshotsQuery.data?.snapshots.length ?? 0) === 0 ? (
                <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
                  No historical snapshots recorded for this account yet.
                </div>
              ) : (
                <div className="space-y-2">
                  {(() => {
                    const snaps = acctSnapshotsQuery.data?.snapshots ?? [];
                    const first = snaps[0];
                    const last = snaps[snaps.length - 1];
                    const growthPct =
                      first && last && snaps.length >= 2 && first.balance_minor !== 0
                        ? ((last.balance_minor - first.balance_minor) / Math.abs(first.balance_minor)) * 100
                        : null;
                    return (
                      <>
                        {growthPct !== null && (
                          <div className="text-xs flex items-center justify-between px-1">
                            <span style={{ color: 'var(--text-secondary)' }}>
                              Period Growth ({first!.snapshot_date} → {last!.snapshot_date})
                            </span>
                            <span
                              className="font-semibold tabular-nums"
                              style={{ color: growthPct >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)' }}
                            >
                              {growthPct >= 0 ? '+' : ''}
                              {growthPct.toFixed(1)}%
                            </span>
                          </div>
                        )}
                        <div className="rounded-xl border divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                          {[...snaps].reverse().map((s) => (
                            <div key={s.id} className="px-3 py-2 flex items-center justify-between text-xs">
                              <div>
                                <span className="font-medium tabular-nums">{s.snapshot_date}</span>
                                <span className="ml-2 text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>
                                  {s.source}
                                </span>
                              </div>
                              <span className="font-semibold tabular-nums">
                                <SensitiveValue
                                  kind="money"
                                  currency={historyAcct.currency}
                                  amountMinor={s.balance_minor}
                                />
                              </span>
                            </div>
                          ))}
                        </div>
                      </>
                    );
                  })()}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {amortAcct && (
        <LoanAmortizationModal
          account={amortAcct}
          onClose={() => setAmortAcct(null)}
        />
      )}

      <PlaidConnectModal
        open={plaidOpen}
        onClose={() => {
          setPlaidOpen(false);
          setPlaidReauthConnId(null);
          setPlaidRemapConnId(null);
        }}
        existingAccounts={allAccounts}
        reauthConnectionId={plaidReauthConnId}
        remapConnectionId={plaidRemapConnId}
      />
    </div>
  );
}
