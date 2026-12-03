import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Scale } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  HouseholdTaxDefaultsPatchResponseSchema,
  TaxJurisdictionsResponseSchema,
} from '../../types/api';
import { DEFAULT_FILING_STATUSES, DEFAULT_US_STATES } from '../../lib/tax-jurisdictions';

export function TaxDefaultsCard({
  initialFilingStatus,
  initialTaxState,
}: {
  initialFilingStatus: string;
  initialTaxState: string;
}) {
  const queryClient = useQueryClient();
  const [defaultFilingStatus, setDefaultFilingStatus] = useState(initialFilingStatus);
  const [defaultTaxState, setDefaultTaxState] = useState(initialTaxState);
  const [taxDefaultsStatus, setTaxDefaultsStatus] = useState<string | null>(null);
  const [taxDefaultsError, setTaxDefaultsError] = useState<string | null>(null);

  const jurisdictionsQuery = useQuery({
    queryKey: ['tax', 'jurisdictions'],
    queryFn: () =>
      apiRequest('/api/v1/tax/jurisdictions', { schema: TaxJurisdictionsResponseSchema }),
    retry: false,
  });

  const saveTaxDefaultsMutation = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/household/tax-defaults', {
        method: 'PATCH',
        body: {
          default_filing_status: defaultFilingStatus,
          default_tax_state: defaultTaxState,
          sync_active_year: true,
        },
        schema: HouseholdTaxDefaultsPatchResponseSchema,
      }),
    onSuccess: () => {
      setTaxDefaultsError(null);
      setTaxDefaultsStatus('Vault tax defaults updated.');
      void queryClient.invalidateQueries({ queryKey: ['tax'] });
      void queryClient.invalidateQueries({ queryKey: ['household'] });
      void queryClient.invalidateQueries({ queryKey: ['auth'] });
      void queryClient.invalidateQueries({ queryKey: ['advisor'] });
    },
    onError: (err) => {
      setTaxDefaultsStatus(null);
      setTaxDefaultsError(err instanceof ApiError ? err.message : 'Failed to update tax defaults.');
    },
  });

  return (
    <section
      data-testid="household-tax-defaults-card"
      className="rounded-[14px] border p-5 space-y-4"
      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex items-center gap-2">
        <Scale className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
        <div>
          <h2 className="text-[15px] font-semibold">Vault Tax Profile Defaults</h2>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Applies to tax estimation, Advisor recommendations, and quarterly calendar deadlines
            across all 50 US states &amp; non-US profiles
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div>
          <label className="block text-xs font-medium mb-1">Default Filing Status</label>
          <select
            aria-label="Default Filing Status"
            data-testid="settings-filing-status-select"
            value={defaultFilingStatus}
            onChange={(e) => setDefaultFilingStatus(e.target.value)}
            className="w-full rounded-lg border px-3 py-1.5 text-sm"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          >
            {(jurisdictionsQuery.data?.filing_statuses ?? DEFAULT_FILING_STATUSES).map((fs) => (
              <option key={fs.code} value={fs.code}>
                {fs.label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium mb-1">Default State / Jurisdiction</label>
          <select
            aria-label="Default Tax State"
            data-testid="settings-tax-state-select"
            value={defaultTaxState}
            onChange={(e) => setDefaultTaxState(e.target.value)}
            className="w-full rounded-lg border px-3 py-1.5 text-sm"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          >
            {(jurisdictionsQuery.data?.states ?? DEFAULT_US_STATES).map((st) => (
              <option key={st.code} value={st.code}>
                {st.code === 'NONE' ? st.name : `${st.name} (${st.code})`}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs">
          {taxDefaultsError && (
            <span style={{ color: 'var(--status-error)' }}>{taxDefaultsError}</span>
          )}
          {taxDefaultsStatus && (
            <span style={{ color: 'var(--status-fresh)' }}>{taxDefaultsStatus}</span>
          )}
        </div>
        <button
          type="button"
          data-testid="save-tax-defaults-btn"
          disabled={saveTaxDefaultsMutation.isPending}
          onClick={() => saveTaxDefaultsMutation.mutate()}
          className="rounded-lg px-3.5 py-1.5 text-xs font-semibold text-white cursor-pointer disabled:opacity-60"
          style={{ backgroundColor: 'var(--brand-primary)' }}
        >
          {saveTaxDefaultsMutation.isPending ? 'Saving…' : 'Save Tax Defaults'}
        </button>
      </div>
    </section>
  );
}
