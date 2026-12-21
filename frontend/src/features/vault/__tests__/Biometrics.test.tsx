import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { VaultGate } from '../VaultGate';
import { BiometricsCard } from '../../settings/BiometricsCard';
import * as webauthnLib from '../../../lib/webauthn';

describe('v3.9.2 Mobile Biometrics (WebAuthn / Passkeys)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('auto-triggers biometric unlock on VaultGate without button tap when user has_passkeys', async () => {
    vi.spyOn(webauthnLib, 'isBiometricsSupported').mockResolvedValue(true);
    const authSpy = vi.spyOn(webauthnLib, 'authenticateBiometricPasskey').mockResolvedValue({
      credential: { id: 'cred-1', rawId: 'cred-1', type: 'public-key', response: {} },
      prfOutput: 'cHJmLW91dHB1dA',
    });

    const onUnlocked = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/vault/users')) {
        return new Response(
          JSON.stringify({
            users: [{ id: 'u-alex', display_name: 'Alex', role: 'primary', has_passkeys: true }],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/auth/webauthn/login/options')) {
        return new Response(
          JSON.stringify({
            challenge_id: 'ch-auto-1',
            options: { challenge: 'YWJj' },
            prf_salts: { 'cred-1': 'c2FsdA' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/auth/webauthn/login/verify')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-alex',
              household_id: 'hh-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex',
              role: 'primary',
            },
            household: { id: 'hh-1', name: 'Synthetic Household' },
            idle_timeout_seconds: 900,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    render(<VaultGate vaultInitialized={true} onUnlocked={onUnlocked} />);

    await waitFor(() => {
      expect(authSpy).toHaveBeenCalledTimes(1);
      expect(onUnlocked).toHaveBeenCalledTimes(1);
      expect(onUnlocked.mock.calls[0]?.[0]?.user?.id).toBe('u-alex');
    });
    fetchSpy.mockRestore();
  });

  it('silently falls back on auto-prompt NotAllowedError and allows manual retry + user switching', async () => {
    vi.spyOn(webauthnLib, 'isBiometricsSupported').mockResolvedValue(true);
    const authSpy = vi
      .spyOn(webauthnLib, 'authenticateBiometricPasskey')
      .mockRejectedValueOnce(new DOMException('Gesture required', 'NotAllowedError'))
      .mockResolvedValueOnce({
        credential: { id: 'cred-1', rawId: 'cred-1', type: 'public-key', response: {} },
        prfOutput: 'cHJmLW91dHB1dA',
      });

    const onUnlocked = vi.fn();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/vault/users')) {
        return new Response(
          JSON.stringify({
            users: [
              { id: 'u-alex', display_name: 'Alex', role: 'primary', has_passkeys: true },
              { id: 'u-jordan', display_name: 'Jordan', role: 'partner', has_passkeys: false },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/auth/webauthn/login/options')) {
        return new Response(
          JSON.stringify({
            challenge_id: 'ch-1',
            options: { challenge: 'YWJj' },
            prf_salts: { 'cred-1': 'c2FsdA' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/auth/webauthn/login/verify')) {
        return new Response(
          JSON.stringify({
            user: {
              id: 'u-alex',
              household_id: 'hh-1',
              email: 'alex@synthetic.example',
              display_name: 'Alex',
              role: 'primary',
            },
            household: { id: 'hh-1', name: 'Synthetic Household' },
            idle_timeout_seconds: 900,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    render(<VaultGate vaultInitialized={true} onUnlocked={onUnlocked} />);

    // Auto-prompt attempted once and silently fell back (no red error alert)
    await waitFor(() => {
      expect(authSpy).toHaveBeenCalledTimes(1);
    });
    expect(screen.queryByRole('alert')).toBeNull();
    expect(screen.getByTestId('vault-biometric-unlock-btn')).toHaveTextContent(
      'Unlock with Face ID / Biometrics',
    );

    // Switching to Jordan (has_passkeys: false) hides biometric button
    fireEvent.click(screen.getByTestId('vault-user-jordan'));
    expect(screen.queryByTestId('vault-biometric-unlock-btn')).toBeNull();

    // Switching back to Alex shows button; manual click retries & unlocks
    fireEvent.click(screen.getByTestId('vault-user-alex'));
    fireEvent.click(await screen.findByTestId('vault-biometric-unlock-btn'));

    await waitFor(() => {
      expect(onUnlocked).toHaveBeenCalledTimes(1);
      expect(onUnlocked.mock.calls[0]?.[0]?.user?.id).toBe('u-alex');
    });
    fetchSpy.mockRestore();
  });

  it('BiometricsCard lists enrolled passkeys, enrolls new device, revokes, and warns on insecure origin', async () => {
    vi.spyOn(webauthnLib, 'isBiometricsSupported').mockResolvedValue(true);
    vi.spyOn(webauthnLib, 'registerBiometricPasskey').mockResolvedValue({
      credential: { id: 'cred-2', rawId: 'cred-2', type: 'public-key', response: {} },
      prfOutput: 'cHJmLW91dHB1dA',
    });

    let credentials: Array<{
      id: string;
      device_name: string;
      rp_id: string;
      mode: string;
      created_at: string;
      last_used_at: string | null;
    }> = [
      {
        id: 'cred-1',
        device_name: 'Mac · Touch ID',
        rp_id: 'localhost',
        mode: 'prf',
        created_at: '2026-12-01T10:00:00Z',
        last_used_at: '2026-12-20T09:00:00Z',
      },
    ];

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/auth/webauthn/credentials') && method === 'GET') {
        return new Response(JSON.stringify({ credentials }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/auth/webauthn/register/options') && method === 'POST') {
        return new Response(
          JSON.stringify({
            challenge_id: 'reg-1',
            options: { challenge: 'YWJj', user: { id: 'YWxleA' } },
            prf_salt: 'c2FsdA',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/auth/webauthn/register/verify') && method === 'POST') {
        const body = JSON.parse(String(init?.body ?? '{}')) as { device_name?: string };
        const created = {
          id: 'cred-2',
          device_name: body.device_name ?? 'iPhone · Face ID',
          rp_id: 'localhost',
          mode: 'prf',
          created_at: '2026-12-21T10:00:00Z',
          last_used_at: null,
        };
        credentials = [created, ...credentials];
        return new Response(JSON.stringify({ credential: created }), {
          status: 201,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/auth/webauthn/credentials/') && method === 'DELETE') {
        const id = url.split('/').pop()!;
        credentials = credentials.filter((c) => c.id !== id);
        return new Response(JSON.stringify({ deleted: true, id }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const origSecure = window.isSecureContext;
    Object.defineProperty(window, 'isSecureContext', { value: true, configurable: true });

    try {
      const { rerender } = render(
        <QueryClientProvider client={qc}>
          <BiometricsCard />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('passkey-row-cred-1')).toHaveTextContent('Mac · Touch ID');
      expect(screen.getByTestId('passkey-row-cred-1')).toHaveTextContent('Hardware PRF');

      // Enroll new device
      fireEvent.change(screen.getByTestId('biometrics-device-name'), {
        target: { value: 'iPhone 16 · Face ID' },
      });
      fireEvent.click(screen.getByTestId('biometrics-enroll-btn'));
      expect(await screen.findByTestId('passkey-row-cred-2')).toHaveTextContent('iPhone 16 · Face ID');

      // Revoke cred-1
      fireEvent.click(screen.getByTestId('revoke-passkey-cred-1'));
      await waitFor(() => {
        expect(screen.queryByTestId('passkey-row-cred-1')).toBeNull();
      });

      // Insecure context displays HTTPS notice
      Object.defineProperty(window, 'isSecureContext', { value: false, configurable: true });
      rerender(
        <QueryClientProvider client={qc}>
          <BiometricsCard />
        </QueryClientProvider>,
      );
      expect(screen.getByTestId('biometrics-insecure-notice')).toBeInTheDocument();
    } finally {
      Object.defineProperty(window, 'isSecureContext', { value: origSecure, configurable: true });
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
