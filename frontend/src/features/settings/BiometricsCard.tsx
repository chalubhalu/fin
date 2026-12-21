import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Fingerprint, Loader2, ShieldAlert, Trash2 } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  detectDeviceName,
  isBiometricsSupported,
  registerBiometricPasskey,
} from '../../lib/webauthn';
import {
  WebAuthnCredentialsResponseSchema,
  WebAuthnRegisterOptionsResponseSchema,
  WebAuthnRegisterVerifyResponseSchema,
} from '../../types/api';

export function BiometricsCard() {
  const queryClient = useQueryClient();
  const [deviceName, setDeviceName] = useState(() => detectDeviceName());
  const [supported, setSupported] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const isSecure = typeof window === 'undefined' ? true : window.isSecureContext;

  useEffect(() => {
    let active = true;
    void isBiometricsSupported().then((ok) => {
      if (active) setSupported(ok);
    });
    return () => {
      active = false;
    };
  }, []);

  const credsQuery = useQuery({
    queryKey: ['auth', 'webauthn', 'credentials'],
    queryFn: () =>
      apiRequest('/api/v1/auth/webauthn/credentials', {
        schema: WebAuthnCredentialsResponseSchema,
      }),
  });

  const enrollMutation = useMutation({
    mutationFn: async () => {
      const name = deviceName.trim() || detectDeviceName();
      const optsRes = await apiRequest('/api/v1/auth/webauthn/register/options', {
        method: 'POST',
        body: { device_name: name },
        schema: WebAuthnRegisterOptionsResponseSchema,
      });
      const { credential, prfOutput } = await registerBiometricPasskey(
        optsRes.options,
        optsRes.prf_salt,
      );
      return apiRequest('/api/v1/auth/webauthn/register/verify', {
        method: 'POST',
        body: {
          challenge_id: optsRes.challenge_id,
          device_name: name,
          credential,
          prf_output: prfOutput,
        },
        schema: WebAuthnRegisterVerifyResponseSchema,
      });
    },
    onSuccess: (res) => {
      setError(null);
      setStatusMsg(`Registered "${res.credential.device_name}" for biometric unlock.`);
      void queryClient.invalidateQueries({ queryKey: ['auth', 'webauthn', 'credentials'] });
    },
    onError: (err) => {
      setStatusMsg(null);
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Failed to register biometrics.',
      );
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (credId: string) =>
      apiRequest(`/api/v1/auth/webauthn/credentials/${encodeURIComponent(credId)}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      setError(null);
      setStatusMsg('Removed biometric passkey.');
      void queryClient.invalidateQueries({ queryKey: ['auth', 'webauthn', 'credentials'] });
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : 'Failed to revoke passkey.');
    },
  });

  const credentials = credsQuery.data?.credentials ?? [];

  return (
    <div
      data-testid="biometrics-card"
      className="pt-4 border-t space-y-3"
      style={{ borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex items-start gap-2.5">
        <Fingerprint className="h-4 w-4 mt-0.5 shrink-0" style={{ color: 'var(--brand-primary)' }} />
        <div>
          <div className="text-sm font-medium">Biometrics &amp; Passkeys (Face ID / Touch ID)</div>
          <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
            Unlock your local encrypted vault with hardware biometrics instead of typing your passphrase.
          </div>
        </div>
      </div>

      {!isSecure && (
        <div
          data-testid="biometrics-insecure-notice"
          className="rounded-lg border px-3 py-2 text-xs flex items-start gap-2"
          style={{
            borderColor: 'var(--status-stale)',
            backgroundColor: 'var(--status-stale-bg)',
            color: 'var(--text-primary)',
          }}
        >
          <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" style={{ color: 'var(--status-stale)' }} />
          <span>
            Biometrics require a secure HTTPS origin (such as Tailscale Serve{' '}
            <code>https://…ts.net</code>) or <code>localhost</code>. Plain HTTP LAN URLs cannot
            access Face ID / Touch ID.
          </span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
        >
          {error}
        </div>
      )}

      {statusMsg && (
        <div
          className="rounded-lg px-3 py-2 text-xs font-medium"
          style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
        >
          {statusMsg}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <input
          type="text"
          aria-label="Device name"
          data-testid="biometrics-device-name"
          value={deviceName}
          onChange={(e) => setDeviceName(e.target.value)}
          placeholder="Device name (e.g. iPhone · Face ID)"
          className="flex-1 min-w-[180px] rounded-lg border px-3 py-1.5 text-xs"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-surface)',
          }}
        />
        <button
          type="button"
          data-testid="biometrics-enroll-btn"
          disabled={!isSecure || supported === false || enrollMutation.isPending}
          onClick={() => enrollMutation.mutate()}
          className="inline-flex items-center gap-1.5 rounded-[10px] px-3.5 py-2 text-xs font-semibold text-white cursor-pointer disabled:opacity-55"
          style={{ backgroundColor: 'var(--brand-primary)' }}
        >
          {enrollMutation.isPending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Fingerprint className="h-3.5 w-3.5" />
          )}
          <span>Enable Face ID / Touch ID / Biometrics</span>
        </button>
      </div>

      {credentials.length > 0 && (
        <div className="space-y-1.5">
          {credentials.map((c) => (
            <div
              key={c.id}
              data-testid={`passkey-row-${c.id}`}
              className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold truncate">{c.device_name}</span>
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                    style={{
                      backgroundColor: 'var(--bg-surface)',
                      color: c.mode === 'prf' ? 'var(--fin-gain)' : 'var(--text-secondary)',
                    }}
                  >
                    {c.mode === 'prf' ? 'Hardware PRF' : 'Device Key Cookie'}
                  </span>
                </div>
                <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                  RP: {c.rp_id}
                  {c.last_used_at ? ` · Last used ${c.last_used_at.slice(0, 10)}` : ''}
                </div>
              </div>
              <button
                type="button"
                data-testid={`revoke-passkey-${c.id}`}
                aria-label={`Revoke ${c.device_name}`}
                disabled={revokeMutation.isPending}
                onClick={() => revokeMutation.mutate(c.id)}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--status-error)',
                }}
              >
                <Trash2 className="h-3 w-3" />
                <span>Revoke</span>
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
