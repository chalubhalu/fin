import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Eye, EyeOff, Fingerprint, Loader2, Lock, ShieldCheck } from 'lucide-react';
import { apiRequest, ApiError, clearInMemoryCsrfToken } from '../../lib/api-client';
import {
  authenticateBiometricPasskey,
  isBiometricsSupported,
} from '../../lib/webauthn';
import {
  AuthMeResponseSchema,
  VaultUsersResponseSchema,
  WebAuthnLoginOptionsResponseSchema,
  type AuthMeResponse,
  type VaultUserPickerItem,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { MemberAvatar } from '../../components/ui/MemberAvatar';

interface VaultGateProps {
  vaultInitialized: boolean;
  onUnlocked: (session: AuthMeResponse) => void;
  onStartDemo?: () => void;
}

export function scorePassphrase(pw: string): { label: string; pct: number; color: string } {
  if (pw.length === 0) return { label: 'Enter a strong passphrase', pct: 0, color: 'var(--border-strong)' };
  if (pw.length < 8) return { label: 'Too short (min 8 chars)', pct: 25, color: 'var(--status-error)' };
  const classes =
    Number(/[a-z]/.test(pw)) +
    Number(/[A-Z]/.test(pw)) +
    Number(/[0-9]/.test(pw)) +
    Number(/[^a-zA-Z0-9]/.test(pw));
  const uniqueChars = new Set(pw).size;
  if (uniqueChars < 5 || classes < 2) {
    return {
      label: 'Weak — add variety (uppercase, numbers, symbols)',
      pct: 35,
      color: 'var(--status-error)',
    };
  }
  if (pw.length < 12 || classes < 3) {
    return { label: 'Fair — recommend 12+ chars & mixed types', pct: 60, color: 'var(--status-stale)' };
  }
  return { label: 'Strong local encryption key', pct: 100, color: 'var(--status-fresh)' };
}

export function VaultGate({ vaultInitialized, onUnlocked, onStartDemo }: VaultGateProps) {
  const [householdName, setHouseholdName] = useState('Our Household');
  const [displayName, setDisplayName] = useState('');
  const [email, setEmail] = useState('');
  const [passphrase, setPassphrase] = useState('');
  const [confirmPassphrase, setConfirmPassphrase] = useState('');
  const [unlockInPrivacy, setUnlockInPrivacy] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [vaultUsers, setVaultUsers] = useState<VaultUserPickerItem[]>([]);
  const [selectedUserId, setSelectedUserId] = useState<string>('');
  const [biometricsSupported, setBiometricsSupported] = useState(false);
  const [bioSubmitting, setBioSubmitting] = useState(false);
  const autoAttemptedUserRef = useRef<string | null>(null);

  const setPrivacyMode = useUiStore((s) => s.setPrivacyMode);
  const strength = scorePassphrase(passphrase);

  useEffect(() => {
    let active = true;
    void isBiometricsSupported().then((ok) => {
      if (active) setBiometricsSupported(ok);
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!vaultInitialized) return;
    let active = true;
    void apiRequest('/api/v1/vault/users', {
      schema: VaultUsersResponseSchema,
      skipAuthRedirect: true,
    })
      .then((res) => {
        if (!active) return;
        setVaultUsers(res.users);
        if (res.users[0]) {
          setSelectedUserId(res.users[0].id);
        }
      })
      .catch(() => {
        // Fallback to email input if /vault/users unavailable
      });
    return () => {
      active = false;
    };
  }, [vaultInitialized]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!vaultInitialized) {
      if (passphrase.length < 8) {
        setError('Passphrase must be at least 8 characters.');
        return;
      }
      if (passphrase !== confirmPassphrase) {
        setError('Passphrases do not match.');
        return;
      }
    }

    setSubmitting(true);
    try {
      const endpoint = vaultInitialized ? '/api/v1/vault/unlock' : '/api/v1/vault/init';
      const payload = vaultInitialized
        ? selectedUserId
          ? { user_id: selectedUserId, passphrase }
          : { email: email.trim(), passphrase }
        : {
            household_name: householdName.trim() || 'My Household',
            display_name: displayName.trim() || 'Owner',
            email: email.trim(),
            passphrase,
          };

      const res = await apiRequest<AuthMeResponse>(endpoint, {
        method: 'POST',
        body: payload,
        schema: AuthMeResponseSchema,
        skipAuthRedirect: true,
      });

      if (unlockInPrivacy) {
        setPrivacyMode(true);
      }
      clearInMemoryCsrfToken();
      setPassphrase('');
      setConfirmPassphrase('');
      onUnlocked(res);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Unable to unlock vault. Please check your credentials.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  const selectedUser = vaultUsers.find((u) => u.id === selectedUserId) ?? null;
  const canBiometricUnlock =
    vaultInitialized && Boolean(selectedUser?.has_passkeys) && biometricsSupported;

  const handleBiometricUnlock = async (isAuto = false) => {
    if (!selectedUserId || bioSubmitting) return;
    setError(null);
    setBioSubmitting(true);
    try {
      const optsRes = await apiRequest('/api/v1/auth/webauthn/login/options', {
        method: 'POST',
        body: { user_id: selectedUserId },
        schema: WebAuthnLoginOptionsResponseSchema,
        skipAuthRedirect: true,
      });
      const { credential, prfOutput } = await authenticateBiometricPasskey(
        optsRes.options,
        optsRes.prf_salts,
      );
      const res = await apiRequest<AuthMeResponse>('/api/v1/auth/webauthn/login/verify', {
        method: 'POST',
        body: {
          challenge_id: optsRes.challenge_id,
          user_id: selectedUserId,
          credential,
          prf_output: prfOutput,
        },
        schema: AuthMeResponseSchema,
        skipAuthRedirect: true,
      });
      if (unlockInPrivacy) {
        setPrivacyMode(true);
      }
      clearInMemoryCsrfToken();
      onUnlocked(res);
    } catch (err) {
      const isGestureOrCancel =
        err instanceof DOMException ||
        (err instanceof Error &&
          (['NotAllowedError', 'AbortError', 'SecurityError'].includes(err.name) ||
            /cancelled|canceled|notallowed/i.test(err.message)));
      if (isAuto && isGestureOrCancel) {
        return;
      }
      if (err instanceof ApiError) {
        setError(err.message);
      } else if (err instanceof Error) {
        setError(err.message);
      } else {
        setError('Biometric unlock failed. You can always use your passphrase below.');
      }
    } finally {
      setBioSubmitting(false);
    }
  };

  useEffect(() => {
    if (
      canBiometricUnlock &&
      selectedUserId &&
      autoAttemptedUserRef.current !== selectedUserId
    ) {
      autoAttemptedUserRef.current = selectedUserId;
      void handleBiometricUnlock(true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canBiometricUnlock, selectedUserId]);

  return (
    <div
      data-testid="vault-gate"
      className="min-h-screen flex items-center justify-center p-4"
      style={{ backgroundColor: 'var(--bg-canvas)' }}
    >
      <div
        className="w-full max-w-md rounded-[14px] border p-6 md:p-8 space-y-6"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="space-y-2 text-center">
          <div
            className="mx-auto h-11 w-11 rounded-xl flex items-center justify-center text-white"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <Lock className="h-5 w-5" />
          </div>
          <h1 className="text-xl font-semibold tracking-tight">
            {vaultInitialized ? 'Unlock Local Vault' : 'Create Encrypted Local Vault'}
          </h1>
          <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
            Encrypted locally on this device with AES-256 SQLCipher. Zero cloud tracking.
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {error}
          </div>
        )}

        {canBiometricUnlock && (
          <div className="space-y-3">
            <button
              type="button"
              data-testid="vault-biometric-unlock-btn"
              disabled={bioSubmitting || submitting}
              onClick={() => void handleBiometricUnlock()}
              className="w-full min-h-[48px] inline-flex items-center justify-center gap-2 rounded-[10px] px-4 py-2.5 text-sm font-semibold text-white cursor-pointer disabled:opacity-60"
              style={{ backgroundColor: 'var(--brand-primary)' }}
            >
              {bioSubmitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Fingerprint className="h-4 w-4" />
              )}
              <span>
                {bioSubmitting ? 'Verifying Biometrics…' : 'Unlock with Face ID / Biometrics'}
              </span>
            </button>
            <div className="flex items-center gap-2 text-[11px]" style={{ color: 'var(--text-muted)' }}>
              <span className="flex-1 h-px" style={{ backgroundColor: 'var(--border-subtle)' }} />
              <span>or use passphrase</span>
              <span className="flex-1 h-px" style={{ backgroundColor: 'var(--border-subtle)' }} />
            </div>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {!vaultInitialized && (
            <>
              <div>
                <label className="block text-xs font-medium mb-1" htmlFor="vault-household">
                  Household Name
                </label>
                <input
                  id="vault-household"
                  type="text"
                  required
                  value={householdName}
                  onChange={(e) => setHouseholdName(e.target.value)}
                  className="w-full rounded-lg border px-3 py-2 text-sm"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1" htmlFor="vault-display-name">
                  Your Name
                </label>
                <input
                  id="vault-display-name"
                  type="text"
                  required
                  placeholder="Alex"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full rounded-lg border px-3 py-2 text-sm"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-surface)',
                  }}
                />
              </div>
            </>
          )}

          {vaultInitialized && vaultUsers.length > 0 ? (
            <div>
              <div className="block text-xs font-medium mb-1.5">Select Member</div>
              <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Vault member">
                {vaultUsers.map((u) => {
                  const active = selectedUserId === u.id;
                  return (
                    <button
                      key={u.id}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      data-testid={`vault-user-${u.display_name.toLowerCase()}`}
                      onClick={() => setSelectedUserId(u.id)}
                      className="flex items-center gap-2 rounded-lg border p-2.5 text-left text-xs cursor-pointer transition-colors"
                      style={{
                        borderColor: active ? 'var(--brand-primary)' : 'var(--border-subtle)',
                        backgroundColor: active ? 'var(--brand-subtle)' : 'transparent',
                      }}
                    >
                      <MemberAvatar
                        displayName={u.display_name}
                        avatarColor={u.avatar_color}
                        size="sm"
                      />
                      <div className="min-w-0">
                        <div className="font-semibold truncate">{u.display_name}</div>
                        <div className="text-[10px] capitalize" style={{ color: 'var(--text-muted)' }}>
                          {u.role}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div>
              <label className="block text-xs font-medium mb-1" htmlFor="vault-email">
                Email
              </label>
              <input
                id="vault-email"
                type="email"
                required
                autoComplete="username"
                placeholder="alex@local.fin"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium mb-1" htmlFor="vault-passphrase">
              Vault Passphrase
            </label>
            <div className="relative">
              <input
                id="vault-passphrase"
                type={showPw ? 'text' : 'password'}
                required
                autoComplete={vaultInitialized ? 'current-password' : 'new-password'}
                value={passphrase}
                onChange={(e) => setPassphrase(e.target.value)}
                className="w-full rounded-lg border px-3 py-2 pr-10 text-sm"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                aria-label={showPw ? 'Hide passphrase' : 'Show passphrase'}
                className="absolute right-2.5 top-2.5 cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            {!vaultInitialized && (
              <div className="mt-1.5 space-y-1">
                <div className="h-1 w-full rounded-full overflow-hidden" style={{ backgroundColor: 'var(--bg-surface-subtle)' }}>
                  <div
                    className="h-full transition-all"
                    style={{ width: `${strength.pct}%`, backgroundColor: strength.color }}
                  />
                </div>
                <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  {strength.label}
                </p>
              </div>
            )}
          </div>

          {!vaultInitialized && (
            <div>
              <label className="block text-xs font-medium mb-1" htmlFor="vault-confirm">
                Confirm Passphrase
              </label>
              <input
                id="vault-confirm"
                type={showPw ? 'text' : 'password'}
                required
                autoComplete="new-password"
                value={confirmPassphrase}
                onChange={(e) => setConfirmPassphrase(e.target.value)}
                className="w-full rounded-lg border px-3 py-2 text-sm"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-surface)',
                }}
              />
            </div>
          )}

          <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
            <input
              type="checkbox"
              checked={unlockInPrivacy}
              onChange={(e) => setUnlockInPrivacy(e.target.checked)}
              className="rounded"
            />
            <span>Unlock in Privacy Mode (mask all balances immediately)</span>
          </label>

          <button
            type="submit"
            disabled={submitting}
            data-testid="vault-submit-btn"
            className="w-full rounded-[10px] py-2.5 text-sm font-semibold text-white cursor-pointer disabled:opacity-60 transition-opacity"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            {submitting
              ? 'Decrypting Vault…'
              : vaultInitialized
                ? 'Unlock Vault'
                : 'Create & Unlock Vault'}
          </button>
        </form>

        <div className="pt-2 border-t space-y-2" style={{ borderColor: 'var(--border-subtle)' }}>
          <button
            type="button"
            data-testid="explore-demo-btn"
            onClick={() => {
              if (onStartDemo) {
                onStartDemo();
                return;
              }
              try {
                window.sessionStorage.setItem('fin_browser_demo', '1');
              } catch {
                // ignore storage errors
              }
              const url = new URL(window.location.href);
              url.searchParams.set('demo', '1');
              window.location.assign(url.toString());
            }}
            className="w-full rounded-[10px] border py-2 text-xs font-medium cursor-pointer transition-colors hover:opacity-90"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-surface-subtle)',
              color: 'var(--text-primary)',
            }}
          >
            Explore Interactive Demo (No Setup Required)
          </button>
        </div>

        <div className="flex items-center justify-center gap-1.5 text-[11px]" style={{ color: 'var(--text-muted)' }}>
          <ShieldCheck className="h-3.5 w-3.5" />
          <span>
            {(() => {
              const host = typeof window !== 'undefined' ? window.location.hostname : '127.0.0.1';
              const isLocal = host === '127.0.0.1' || host === 'localhost' || host === '::1';
              return isLocal
                ? `Bound to ${host} · Zero-token browser storage`
                : `Origin: ${host} · Zero-token browser storage`;
            })()}
          </span>
        </div>
      </div>
    </div>
  );
}
