import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, KeyRound, Landmark, Link2, ShieldCheck, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  PlaidConfigSchema,
  PlaidExchangeResponseSchema,
  PlaidFinalizeResponseSchema,
  PlaidLinkTokenResponseSchema,
  SyncRunResponseSchema,
  type AccountDTO,
  type PlaidExchangeResponse,
  type PlaidFinalizeResponse,
} from '../../types/api';
import { formatMinorMoney } from '../../lib/money';
import { Button } from '../../components/ui/Button';
import { AccountTypeIcon, InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';

declare global {
  interface Window {
    Plaid?: {
      create: (config: {
        token: string;
        onSuccess: (
          public_token: string,
          metadata: { institution?: { name?: string; institution_id?: string } },
        ) => void;
        onExit?: (err: { display_message?: string; error_message?: string } | null) => void;
      }) => { open: () => void; destroy?: () => void };
    };
  }
}

export function loadPlaidLinkScript(): Promise<NonNullable<Window['Plaid']>> {
  if (window.Plaid) return Promise.resolve(window.Plaid);
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-plaid-link="true"]');
    if (existing) {
      existing.addEventListener('load', () => {
        if (window.Plaid) resolve(window.Plaid);
        else reject(new Error('Plaid Link failed to initialize.'));
      });
      existing.addEventListener('error', () => reject(new Error('Failed to load Plaid Link SDK.')));
      return;
    }
    const script = document.createElement('script');
    script.src = 'https://cdn.plaid.com/link/v2/stable/link-initialize.js';
    script.async = true;
    script.dataset['plaidLink'] = 'true';
    script.onload = () => {
      if (window.Plaid) resolve(window.Plaid);
      else reject(new Error('Plaid Link failed to initialize.'));
    };
    script.onerror = () => reject(new Error('Failed to load Plaid Link SDK.'));
    document.head.appendChild(script);
  });
}

interface RowMappingState {
  plaid_account_id: string;
  action: 'link_existing' | 'create_new' | 'skip';
  existing_account_id: string;
  visibility: 'household' | 'private';
}

export function PlaidConnectModal({
  open,
  onClose,
  existingAccounts,
  reauthConnectionId = null,
  remapConnectionId = null,
}: {
  open: boolean;
  onClose: () => void;
  existingAccounts: AccountDTO[];
  reauthConnectionId?: string | null;
  remapConnectionId?: string | null;
}) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [changingKeys, setChangingKeys] = useState(false);

  const [env, setEnv] = useState<'production' | 'sandbox'>('sandbox');
  const [clientId, setClientId] = useState('');
  const [secret, setSecret] = useState('');
  const [error, setError] = useState<string | null>(null);

  const [launchingLink, setLaunchingLink] = useState(false);
  const [remapping, setRemapping] = useState(false);
  const [exchangeData, setExchangeData] = useState<PlaidExchangeResponse | null>(null);
  const [mappings, setMappings] = useState<Record<string, RowMappingState>>({});
  const [finalizeResult, setFinalizeResult] = useState<PlaidFinalizeResponse | null>(null);
  const [reauthDoneMsg, setReauthDoneMsg] = useState<string | null>(null);

  const configQuery = useQuery({
    queryKey: ['plaid', 'config'],
    queryFn: () => apiRequest('/api/v1/plaid/config', { schema: PlaidConfigSchema }),
    enabled: open,
  });

  useEffect(() => {
    if (!open) {
      setStep(1);
      setChangingKeys(false);
      setError(null);
      setExchangeData(null);
      setMappings({});
      setFinalizeResult(null);
      setReauthDoneMsg(null);
      setLaunchingLink(false);
      setRemapping(false);
    }
  }, [open]);

  useEffect(() => {
    const cfg = configQuery.data;
    if (!open || !cfg || remapConnectionId) return;
    setEnv(cfg.env);
    if ((cfg.configured && !changingKeys && step === 1) || reauthConnectionId) {
      setStep(2);
    }
  }, [open, configQuery.data, changingKeys, step, reauthConnectionId, remapConnectionId]);

  useEffect(() => {
    if (!open || !remapConnectionId) return;
    let cancelled = false;
    setRemapping(true);
    setError(null);
    void apiRequest(`/api/v1/plaid/connections/${remapConnectionId}/remap`, {
      method: 'POST',
      body: {},
      schema: PlaidExchangeResponseSchema,
    })
      .then((ex) => {
        if (cancelled) return;
        const initMap: Record<string, RowMappingState> = {};
        for (const a of ex.discovered_accounts) {
          initMap[a.plaid_account_id] = {
            plaid_account_id: a.plaid_account_id,
            action: a.suggested_existing_account_id ? 'link_existing' : 'create_new',
            existing_account_id: a.suggested_existing_account_id ?? existingAccounts[0]?.id ?? '',
            visibility: 'household',
          };
        }
        setExchangeData(ex);
        setMappings(initMap);
        setStep(3);
        void queryClient.invalidateQueries({ queryKey: ['connections'] });
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : 'Failed to load Plaid accounts for re-mapping.');
      })
      .finally(() => {
        if (!cancelled) setRemapping(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, remapConnectionId, existingAccounts, queryClient]);

  const invalidateAllFinance = () => {
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['connections'] });
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    void queryClient.invalidateQueries({ queryKey: ['holdings'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
    void queryClient.invalidateQueries({ queryKey: ['overview'] });
  };

  const saveConfig = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/plaid/config', {
        method: 'PUT',
        body: { env, client_id: clientId.trim(), secret: secret.trim() },
        schema: PlaidConfigSchema,
      }),
    onSuccess: () => {
      setError(null);
      setSecret('');
      setChangingKeys(false);
      void queryClient.invalidateQueries({ queryKey: ['plaid', 'config'] });
      setStep(2);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save Plaid config.'),
  });

  const finalizeMutation = useMutation({
    mutationFn: () => {
      if (!exchangeData) throw new Error('Missing Plaid exchange session.');
      const payload = exchangeData.discovered_accounts.map((acct) => {
        const m = mappings[acct.plaid_account_id];
        return {
          plaid_account_id: acct.plaid_account_id,
          action: m?.action ?? 'create_new',
          existing_account_id: m?.action === 'link_existing' ? m.existing_account_id || null : null,
          visibility: m?.visibility ?? 'household',
        };
      });
      return apiRequest(`/api/v1/plaid/connections/${exchangeData.connection.id}/finalize`, {
        method: 'POST',
        body: { mappings: payload },
        schema: PlaidFinalizeResponseSchema,
      });
    },
    onSuccess: (res) => {
      setError(null);
      setFinalizeResult(res);
      invalidateAllFinance();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to finalize accounts.'),
  });

  const hasSelectedEnvSecret =
    env === 'sandbox' ? !!configQuery.data?.has_sandbox_secret : !!configQuery.data?.has_production_secret;

  const handleSaveConfig = (e: FormEvent) => {
    e.preventDefault();
    if (!clientId.trim() && !configQuery.data?.configured) {
      setError('Enter your Plaid Client ID.');
      return;
    }
    if (!secret.trim() && !hasSelectedEnvSecret) {
      setError(`Enter your Plaid ${env} Secret.`);
      return;
    }
    saveConfig.mutate();
  };

  const handleLaunchPlaidLink = async () => {
    setError(null);
    setLaunchingLink(true);
    try {
      const tokenRes = await apiRequest('/api/v1/plaid/link-token', {
        method: 'POST',
        body: reauthConnectionId
          ? { connection_id: reauthConnectionId }
          : { connection_id: null, products: ['transactions'] },
        schema: PlaidLinkTokenResponseSchema,
      });
      const plaidSdk = await loadPlaidLinkScript();
      const handler = plaidSdk.create({
        token: tokenRes.link_token,
        onSuccess: async (publicToken, metadata) => {
          try {
            if (reauthConnectionId) {
              await new Promise((r) => setTimeout(r, 2500));
              let syncRes = await apiRequest(`/api/v1/connections/${reauthConnectionId}/sync`, {
                method: 'POST',
                schema: SyncRunResponseSchema,
              });
              if (syncRes.status === 'needs_reauth') {
                await new Promise((r) => setTimeout(r, 4000));
                syncRes = await apiRequest(`/api/v1/connections/${reauthConnectionId}/sync`, {
                  method: 'POST',
                  schema: SyncRunResponseSchema,
                });
              }
              invalidateAllFinance();
              if (syncRes.status === 'needs_reauth') {
                setError(
                  'Plaid still reports login required for this institution (non-OAuth MFA institutions like 529 plans may lag or require fresh MFA on every sync). Wait a few seconds and click Sync, or archive the Plaid link and update via quarterly PDF statements / manual balance.',
                );
              } else {
                setReauthDoneMsg('Re-authenticated and synced successfully.');
              }
              setLaunchingLink(false);
              return;
            }
            const ex = await apiRequest('/api/v1/plaid/exchange', {
              method: 'POST',
              body: {
                public_token: publicToken,
                institution_name: metadata?.institution?.name ?? null,
                institution_id: metadata?.institution?.institution_id ?? null,
              },
              schema: PlaidExchangeResponseSchema,
            });
            const initMap: Record<string, RowMappingState> = {};
            for (const a of ex.discovered_accounts) {
              initMap[a.plaid_account_id] = {
                plaid_account_id: a.plaid_account_id,
                action: a.suggested_existing_account_id ? 'link_existing' : 'create_new',
                existing_account_id: a.suggested_existing_account_id ?? existingAccounts[0]?.id ?? '',
                visibility: 'household',
              };
            }
            setExchangeData(ex);
            setMappings(initMap);
            setStep(3);
          } catch (err) {
            setError(
              err instanceof ApiError
                ? err.message
                : reauthConnectionId
                  ? 'Failed to sync after re-authentication. Please click Sync or retry Re-auth.'
                  : 'Failed to exchange Plaid token.',
            );
          } finally {
            setLaunchingLink(false);
          }
        },
        onExit: (exitErr) => {
          setLaunchingLink(false);
          if (exitErr?.display_message || exitErr?.error_message) {
            setError(exitErr.display_message ?? exitErr.error_message ?? 'Plaid Link exited.');
          }
        },
      });
      handler.open();
    } catch (err) {
      setLaunchingLink(false);
      setError(err instanceof Error ? err.message : 'Failed to launch Plaid Link.');
    }
  };

  if (!open) return null;

  const cfg = configQuery.data;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Connect via Plaid"
      data-testid="plaid-connect-modal"
    >
      <div
        className="w-full max-w-2xl max-h-[90vh] flex flex-col rounded-[14px] border overflow-hidden"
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
          <div className="flex items-center gap-2">
            <Landmark className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <div>
              <h3 className="text-sm font-semibold">
                {remapConnectionId
                  ? 'Re-map & Restore Plaid Accounts'
                  : reauthConnectionId
                    ? 'Re-authenticate Plaid Connection'
                    : 'Connect Institution via Plaid'}
              </h3>
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                Step {step} of {reauthConnectionId ? 2 : 3} · Read-only sync encrypted in SQLCipher
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Plaid modal"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {error && (
            <div
              role="alert"
              className="rounded-lg p-3 text-xs font-medium whitespace-normal break-words leading-relaxed"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              {error}
            </div>
          )}

          {remapping ? (
            <div className="py-12 text-center text-xs" style={{ color: 'var(--text-muted)' }}>
              Fetching accounts from Plaid and restoring connection…
            </div>
          ) : step === 1 && (
            <form onSubmit={handleSaveConfig} className="space-y-4">
              <div
                className="rounded-xl border p-3.5 text-xs space-y-1.5"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="font-semibold flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <KeyRound className="h-3.5 w-3.5" style={{ color: 'var(--brand-primary)' }} />
                    <span>
                      {cfg?.owner_display_name
                        ? `Plaid Account for ${cfg.owner_display_name}`
                        : 'Plaid API Credentials (dashboard.plaid.com)'}
                    </span>
                  </div>
                  {cfg?.owner_display_name && (
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                      style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                    >
                      Profile-Scoped
                    </span>
                  )}
                </div>
                <p style={{ color: 'var(--text-secondary)' }}>
                  Enter your Client ID and Secret from <strong>dashboard.plaid.com → Developers → Keys</strong>.
                  Keys are encrypted with your local vault DEK and never written to plaintext files. Each
                  partner profile stores its own encrypted Plaid keys and gets its own 10-item Trial allowance.
                </p>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-medium" htmlFor="plaid-env-select">
                  Environment
                </label>
                <Select
                  id="plaid-env-select"
                  value={env}
                  onChange={(e) => setEnv(e.target.value as 'production' | 'sandbox')}
                >
                  <option value="sandbox">
                    Sandbox — Free Unlimited Test Mode (Recommended for testing)
                  </option>
                  <option value="production">
                    Production — Trial Plan (up to 10 free live institutions)
                  </option>
                </Select>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-medium" htmlFor="plaid-client-id">
                  Client ID
                </label>
                <TextInput
                  id="plaid-client-id"
                  placeholder={cfg?.client_id_masked ? `Saved: ${cfg.client_id_masked} (leave blank to keep)` : 'Enter Plaid client_id'}
                  value={clientId}
                  onChange={(e) => setClientId(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label className="block text-xs font-medium" htmlFor="plaid-secret">
                    Secret
                  </label>
                  {hasSelectedEnvSecret && (
                    <span className="text-[11px] font-medium" style={{ color: 'var(--fin-gain)' }}>
                      Saved in encrypted vault (leave blank to keep)
                    </span>
                  )}
                </div>
                <input
                  id="plaid-secret"
                  type="password"
                  placeholder={hasSelectedEnvSecret ? 'Saved in encrypted vault (leave blank to keep)' : 'Enter Plaid secret'}
                  value={secret}
                  onChange={(e) => setSecret(e.target.value)}
                  className="w-full rounded-[10px] border px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
                  style={{
                    backgroundColor: 'var(--bg-surface)',
                    borderColor: 'var(--border-strong)',
                  }}
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2">
                {cfg?.configured && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setChangingKeys(false);
                      setStep(2);
                    }}
                  >
                    Cancel
                  </Button>
                )}
                <Button type="submit" variant="primary" size="sm" loading={saveConfig.isPending}>
                  Save &amp; Continue
                </Button>
              </div>
            </form>
          )}

          {step === 2 && (
            <div className="space-y-4">
              {reauthDoneMsg ? (
                <div className="space-y-4 text-center py-4">
                  <CheckCircle2 className="h-8 w-8 mx-auto" style={{ color: 'var(--fin-gain)' }} />
                  <div className="text-sm font-semibold">{reauthDoneMsg}</div>
                  <Button type="button" variant="primary" size="sm" onClick={onClose}>
                    Done
                  </Button>
                </div>
              ) : (
                <>
                  <div
                    className="rounded-xl border p-4 space-y-2"
                    style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-semibold">
                        <ShieldCheck className="h-4 w-4" style={{ color: 'var(--fin-gain)' }} />
                        <span>
                          Plaid {env === 'production' ? 'Production (Trial Plan)' : 'Sandbox'} Ready
                        </span>
                      </div>
                      <span
                        className="rounded-full px-2.5 py-0.5 text-[11px] font-medium tabular-nums"
                        style={{ backgroundColor: 'var(--bg-surface)', color: 'var(--text-secondary)' }}
                      >
                        {cfg?.item_count ?? 0} / {cfg?.max_trial_items ?? 10} Trial items used
                      </span>
                    </div>
                    <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                      {reauthConnectionId
                        ? 'Launch Plaid Link in Update Mode to refresh credentials without using another Trial item.'
                        : 'Launch Plaid Link to securely authenticate with your bank, card, or brokerage.'}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {!reauthConnectionId ? (
                      <button
                        type="button"
                        onClick={() => {
                          setChangingKeys(true);
                          setStep(1);
                        }}
                        className="text-xs font-medium underline cursor-pointer"
                        style={{ color: 'var(--text-secondary)' }}
                      >
                        Change API keys
                      </button>
                    ) : (
                      <span />
                    )}
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      loading={launchingLink}
                      data-testid="launch-plaid-link-btn"
                      onClick={() => void handleLaunchPlaidLink()}
                    >
                      <Link2 className="h-3.5 w-3.5" />
                      <span>{reauthConnectionId ? 'Re-authenticate via Plaid Link' : 'Launch Plaid Link'}</span>
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}

          {step === 3 && exchangeData && (
            <div className="space-y-4">
              {finalizeResult ? (
                <div className="space-y-4 text-center py-4" data-testid="plaid-finalize-summary">
                  <CheckCircle2 className="h-8 w-8 mx-auto" style={{ color: 'var(--fin-gain)' }} />
                  <div className="text-sm font-semibold">
                    Connected {exchangeData.connection.display_name}
                  </div>
                  <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    {finalizeResult.linked_count} existing account(s) linked · {finalizeResult.created_count} new account(s) created
                    {finalizeResult.sync_result
                      ? ` · ${finalizeResult.sync_result.txns_added} transactions synced`
                      : ''}
                    .
                  </p>
                  <Button type="button" variant="primary" size="sm" onClick={onClose}>
                    Done
                  </Button>
                </div>
              ) : (
                <>
                  <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                    Found <strong>{exchangeData.discovered_accounts.length}</strong> account(s) at{' '}
                    <strong>{exchangeData.connection.display_name}</strong>. Link to existing accounts to
                    preserve history or create new ones.
                  </div>

                  <div className="space-y-2.5">
                    {exchangeData.discovered_accounts.map((acct) => {
                      const row = mappings[acct.plaid_account_id];
                      const action = row?.action ?? 'create_new';
                      return (
                        <div
                          key={acct.plaid_account_id}
                          className="rounded-xl border p-3 space-y-2"
                          style={{ borderColor: 'var(--border-subtle)' }}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 text-xs">
                              <InstitutionBadge
                                institutionId={exchangeData.connection.institution_id}
                                customName={exchangeData.connection.display_name}
                                accountName={acct.name}
                                logoDataUrl={exchangeData.connection.logo_data_url}
                                size="sm"
                              />
                              <span className="font-semibold">{acct.name}</span>
                              {acct.mask_last4 && (
                                <span style={{ color: 'var(--text-muted)' }}> ••{acct.mask_last4}</span>
                              )}
                              <span
                                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] capitalize"
                                style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                              >
                                <AccountTypeIcon accountClass={acct.account_class} className="h-3 w-3" />
                                <span>{acct.account_class}</span>
                              </span>
                            </div>
                            <span className="text-xs font-semibold tabular-nums">
                              {formatMinorMoney(acct.balance_minor, acct.currency)}
                            </span>
                          </div>

                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                            <Select
                              compact
                              aria-label={`Action for ${acct.name}`}
                              value={action}
                              onChange={(e) =>
                                setMappings((prev) => ({
                                  ...prev,
                                  [acct.plaid_account_id]: {
                                    plaid_account_id: acct.plaid_account_id,
                                    action: e.target.value as RowMappingState['action'],
                                    existing_account_id:
                                      prev[acct.plaid_account_id]?.existing_account_id ??
                                      acct.suggested_existing_account_id ??
                                      existingAccounts[0]?.id ??
                                      '',
                                    visibility: prev[acct.plaid_account_id]?.visibility ?? 'household',
                                  },
                                }))
                              }
                            >
                              {existingAccounts.length > 0 && (
                                <option value="link_existing">
                                  {acct.suggested_existing_account_name
                                    ? `Link to existing: ${acct.suggested_existing_account_name}`
                                    : 'Link to existing account'}
                                </option>
                              )}
                              <option value="create_new">Create as new account</option>
                              <option value="skip">Skip</option>
                            </Select>

                            {action === 'link_existing' && existingAccounts.length > 0 && (
                              <Select
                                compact
                                aria-label={`Existing account for ${acct.name}`}
                                value={row?.existing_account_id ?? ''}
                                onChange={(e) =>
                                  setMappings((prev) => ({
                                    ...prev,
                                    [acct.plaid_account_id]: {
                                      ...prev[acct.plaid_account_id]!,
                                      existing_account_id: e.target.value,
                                    },
                                  }))
                                }
                              >
                                {existingAccounts.map((ea) => (
                                  <option key={ea.id} value={ea.id}>
                                    {ea.name}
                                    {ea.mask_last4 ? ` (••${ea.mask_last4})` : ''}
                                  </option>
                                ))}
                              </Select>
                            )}

                            {action === 'create_new' && (
                              <Select
                                compact
                                aria-label={`Visibility for ${acct.name}`}
                                value={row?.visibility ?? 'household'}
                                onChange={(e) =>
                                  setMappings((prev) => ({
                                    ...prev,
                                    [acct.plaid_account_id]: {
                                      ...prev[acct.plaid_account_id]!,
                                      visibility: e.target.value as 'household' | 'private',
                                    },
                                  }))
                                }
                              >
                                <option value="household">Household (Shared)</option>
                                <option value="private">Private</option>
                              </Select>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2">
                    <Button type="button" variant="secondary" size="sm" onClick={onClose}>
                      Cancel
                    </Button>
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      loading={finalizeMutation.isPending}
                      data-testid="plaid-finalize-btn"
                      onClick={() => finalizeMutation.mutate()}
                    >
                      Confirm &amp; Sync
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
