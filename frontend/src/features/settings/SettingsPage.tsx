import { useQuery } from '@tanstack/react-query';
import { Globe } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import { DeploymentStatusResponseSchema, type AuthMeResponse } from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { BackupSyncCard } from './BackupSyncCard';
import { BiometricsCard } from './BiometricsCard';
import { FinanceAuditCard } from './FinanceAuditCard';
import { LocalLlmCard } from './LocalLlmCard';
import { PrivacyEgressCard } from './PrivacyEgressCard';
import { TaxDefaultsCard } from './TaxDefaultsCard';

export function SettingsPage({
  session,
  onLockVault,
}: {
  session: AuthMeResponse;
  onLockVault: () => void;
}) {
  const theme = useUiStore((s) => s.theme);
  const setTheme = useUiStore((s) => s.setTheme);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const setPrivacyMode = useUiStore((s) => s.setPrivacyMode);
  const strictPrivacyCharts = useUiStore((s) => s.strictPrivacyCharts);
  const setStrictPrivacyCharts = useUiStore((s) => s.setStrictPrivacyCharts);
  const idleTimeoutMinutes = useUiStore((s) => s.idleTimeoutMinutes);
  const setIdleTimeoutMinutes = useUiStore((s) => s.setIdleTimeoutMinutes);
  const scope = useUiStore((s) => s.scope);

  const deploymentQuery = useQuery({
    queryKey: ['system', 'deployment-status'],
    queryFn: () =>
      apiRequest('/api/v1/system/deployment-status', {
        schema: DeploymentStatusResponseSchema,
      }),
  });

  const dep = deploymentQuery.data;
  const modeLabel =
    dep?.deployment_mode === 'remote'
      ? dep.remote_proxy === 'cloudflare_access'
        ? 'Remote · Cloudflare Access'
        : dep.remote_proxy === 'render'
          ? 'Remote · Render HTTPS'
          : 'Remote · Tailscale HTTPS'
      : 'Local Loopback (127.0.0.1)';

  return (
    <div className="max-w-2xl space-y-5">
      {/* Remote Access & Tailscale Status (v0.5) */}
      <section
        className="rounded-[14px] border p-5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Globe className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
            <h2 className="text-[15px] font-semibold">Remote Access &amp; Tailscale Status</h2>
          </div>
          <span
            data-testid="deployment-mode-badge"
            className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
            style={{
              backgroundColor: dep?.tls_active
                ? 'var(--status-fresh-bg)'
                : 'var(--bg-surface-subtle)',
              color: dep?.tls_active ? 'var(--status-fresh)' : 'var(--text-secondary)',
            }}
          >
            {modeLabel}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Public Origin</div>
            <div className="font-medium mt-0.5 truncate">
              {dep?.public_origin ?? 'Loopback Only (http://127.0.0.1:8420)'}
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Transport &amp; Version</div>
            <div className="font-medium mt-0.5">
              {dep?.tls_active ? 'HTTPS / TLS Active' : 'Localhost HTTP'} · v
              {dep?.version ?? '3.23.8'}
            </div>
          </div>
        </div>
      </section>

      <BackupSyncCard />

      {/* Vault & Session Security */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <h2 className="text-[15px] font-semibold">Vault &amp; Session Security</h2>
        <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Active session: <strong>{session.user.email}</strong>
        </div>

        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium">Idle Auto-Lock Timeout</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Automatically clears memory cache and locks vault after inactivity
            </div>
          </div>
          <select
            value={idleTimeoutMinutes}
            onChange={(e) => setIdleTimeoutMinutes(Number(e.target.value))}
            className="rounded-lg border px-3 py-1.5 text-sm"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          >
            <option value={5}>5 minutes</option>
            <option value={15}>15 minutes (Default)</option>
            <option value={30}>30 minutes</option>
            <option value={60}>60 minutes</option>
          </select>
        </div>

        <div className="pt-2">
          <button
            type="button"
            onClick={onLockVault}
            className="rounded-[10px] border px-4 py-2 text-xs font-semibold cursor-pointer"
            style={{
              borderColor: 'var(--status-error)',
              color: 'var(--status-error)',
            }}
          >
            Lock Vault Now (⌘⇧L)
          </button>
        </div>

        <BiometricsCard />
      </section>

      <TaxDefaultsCard
        initialFilingStatus={session.household.default_filing_status ?? 'mfj'}
        initialTaxState={session.household.default_tax_state ?? 'CA'}
      />

      <LocalLlmCard />

      {/* Privacy & Appearance */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <h2 className="text-[15px] font-semibold">Privacy &amp; Appearance</h2>

        <label className="flex items-center justify-between cursor-pointer">
          <div>
            <div className="text-sm font-medium">Privacy Mode (⌘⇧P / Shift+P)</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Redacts dollar amounts and account masks from DOM text nodes
            </div>
          </div>
          <input
            type="checkbox"
            checked={privacyMode}
            onChange={(e) => setPrivacyMode(e.target.checked)}
          />
        </label>

        <label className="flex items-center justify-between cursor-pointer">
          <div>
            <div className="text-sm font-medium">Strict Privacy Mode on Charts</div>
            <div className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Additionally blurs chart curves while Privacy Mode is active
            </div>
          </div>
          <input
            type="checkbox"
            checked={strictPrivacyCharts}
            onChange={(e) => setStrictPrivacyCharts(e.target.checked)}
          />
        </label>

        <div className="flex items-center justify-between">
          <div className="text-sm font-medium">Theme</div>
          <div className="inline-flex gap-2 text-xs">
            <button
              type="button"
              onClick={() => setTheme('light')}
              className="rounded-lg border px-3 py-1.5 font-medium cursor-pointer"
              style={{
                borderColor: theme === 'light' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              Light
            </button>
            <button
              type="button"
              onClick={() => setTheme('dark')}
              className="rounded-lg border px-3 py-1.5 font-medium cursor-pointer"
              style={{
                borderColor: theme === 'dark' ? 'var(--brand-primary)' : 'var(--border-subtle)',
              }}
            >
              Dark
            </button>
          </div>
        </div>
      </section>

      <PrivacyEgressCard />

      <div id="finance-audit">
        <FinanceAuditCard scope={scope} />
      </div>
    </div>
  );
}
