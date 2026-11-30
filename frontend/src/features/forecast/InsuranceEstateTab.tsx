import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Eye, Plus, Shield, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { EstateReadinessResponseSchema, type EstateChecklistItem, type ViewScope } from '../../types/api';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { DocumentPreviewModal } from '../../components/ui/DocumentPreviewModal';
import { Select } from '../../components/ui/Select';
import { TextInput } from '../../components/ui/TextInput';
import { parseAmountToMinor } from '../../lib/money';

export function InsuranceEstateTab({ scope }: { scope: ViewScope }) {
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [policyType, setPolicyType] = useState('term_life');
  const [label, setLabel] = useState('Term Life Insurance');
  const [provider, setProvider] = useState('');
  const [coverageInput, setCoverageInput] = useState('');
  const [premiumInput, setPremiumInput] = useState('');
  const [renewalDate, setRenewalDate] = useState('');
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const estateQuery = useQuery({
    queryKey: ['estate', 'readiness', scope],
    queryFn: () =>
      apiRequest(`/api/v1/estate/readiness?scope=${scope}`, {
        schema: EstateReadinessResponseSchema,
      }),
  });

  const createPolicy = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/estate/policies', { method: 'POST', body }),
    onSuccess: () => {
      setModalOpen(false);
      setProvider('');
      setCoverageInput('');
      setPremiumInput('');
      setRenewalDate('');
      setError(null);
      void queryClient.invalidateQueries({ queryKey: ['estate'] });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to save policy.'),
  });

  const deletePolicy = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/estate/policies/${id}`, { method: 'DELETE' }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['estate'] }),
  });

  const updateChecklist = useMutation({
    mutationFn: ({ itemKey, status }: { itemKey: string; status: EstateChecklistItem['status'] }) =>
      apiRequest(`/api/v1/estate/checklist/${itemKey}`, { method: 'PATCH', body: { status } }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['estate'] }),
  });

  const handleAddPolicy = (e: FormEvent) => {
    e.preventDefault();
    if (!label.trim()) return;
    createPolicy.mutate({
      policy_type: policyType,
      label: label.trim(),
      provider: provider.trim() || 'Unspecified',
      coverage_minor: parseAmountToMinor(coverageInput || '0', 'USD') ?? 0,
      annual_premium_minor: parseAmountToMinor(premiumInput || '0', 'USD') ?? 0,
      renewal_date: renewalDate || null,
      visibility: 'household',
    });
  };

  const policies = estateQuery.data?.policies ?? [];
  const checklist = estateQuery.data?.checklist ?? [];
  const completeCount = checklist.filter((c) => c.status === 'complete').length;

  return (
    <div className="space-y-5" data-testid="insurance-estate-tab">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Insurance Coverage Matrix */}
        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Shield className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
              <h3 className="text-sm font-semibold">Insurance Coverage Matrix</h3>
            </div>
            <Button type="button" variant="primary" size="sm" onClick={() => setModalOpen(true)} data-testid="add-policy-btn">
              <Plus className="h-3.5 w-3.5" />
              <span>Add Policy</span>
            </Button>
          </div>

          {policies.length === 0 ? (
            <div className="rounded-xl border border-dashed p-6 text-center text-xs" style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}>
              No insurance policies logged yet. Add Term Life, Umbrella, Home, or Disability coverage.
            </div>
          ) : (
            <div className="space-y-2.5">
              {policies.map((p) => (
                <div
                  key={p.id}
                  className="rounded-xl border p-3 flex items-center justify-between gap-3 text-xs"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold">{p.label}</span>
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase"
                        style={{
                          backgroundColor:
                            p.status === 'active'
                              ? 'var(--status-fresh-bg)'
                              : p.status === 'renewing_soon'
                                ? 'var(--status-stale-bg)'
                                : 'var(--status-error-bg)',
                          color:
                            p.status === 'active'
                              ? 'var(--status-fresh)'
                              : p.status === 'renewing_soon'
                                ? 'var(--status-stale)'
                                : 'var(--status-error)',
                        }}
                      >
                        {p.status.replace('_', ' ')}
                      </span>
                    </div>
                    <div className="mt-1" style={{ color: 'var(--text-secondary)' }}>
                      {p.provider ?? p.policy_type} · Coverage{' '}
                      <SensitiveValue kind="money" amountMinor={p.coverage_minor} showCents={false} /> ·{' '}
                      <SensitiveValue kind="money" amountMinor={p.annual_premium_minor} showCents={false} />/yr
                      {p.renewal_date ? ` · Renews ${p.renewal_date}` : ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {p.document_id && (
                      <button
                        type="button"
                        onClick={() => setPreviewDocId(p.document_id ?? null)}
                        className="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium cursor-pointer"
                        style={{ borderColor: 'var(--border-subtle)', color: 'var(--brand-primary)' }}
                      >
                        <Eye className="h-3 w-3" />
                        <span>View</span>
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label={`Delete ${p.label}`}
                      onClick={() => deletePolicy.mutate(p.id)}
                      className="p-1 cursor-pointer shrink-0"
                      style={{ color: 'var(--status-error)' }}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Estate & Beneficiaries Checklist */}
        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Estate &amp; Beneficiaries Checklist</h3>
            <span
              className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
              style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
            >
              {completeCount} of {checklist.length} complete
            </span>
          </div>

          <div className="space-y-2">
            {checklist.map((item) => (
              <div
                key={item.item_key}
                data-testid={`estate-item-${item.item_key}`}
                className="rounded-xl border p-3 flex items-center justify-between gap-3 text-xs"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <span className="font-medium">{item.title}</span>
                <div className="w-36 shrink-0">
                  <Select
                    compact
                    aria-label={`Status for ${item.title}`}
                    value={item.status}
                    onChange={(e) =>
                      updateChecklist.mutate({
                        itemKey: item.item_key,
                        status: e.target.value as EstateChecklistItem['status'],
                      })
                    }
                  >
                    <option value="missing">Missing</option>
                    <option value="in_progress">In Progress</option>
                    <option value="complete">Complete</option>
                  </Select>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Add Insurance Policy">
          <div className="w-full max-w-md rounded-[14px] border p-5 space-y-4" style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)', boxShadow: 'var(--shadow-popover)' }}>
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold">Add Insurance Policy</h3>
              <button type="button" onClick={() => setModalOpen(false)} aria-label="Close modal" className="p-1 cursor-pointer">
                <X className="h-4 w-4" />
              </button>
            </div>
            {error && (
              <div role="alert" className="rounded-lg px-3 py-2 text-xs font-medium" style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}>
                {error}
              </div>
            )}
            <form onSubmit={handleAddPolicy} className="space-y-3">
              <Select
                label="Policy Type"
                value={policyType}
                onChange={(e) => {
                  setPolicyType(e.target.value);
                  const names: Record<string, string> = {
                    term_life: 'Term Life Insurance',
                    umbrella: 'Personal Umbrella Policy',
                    home_renters: 'Homeowners / Renters',
                    auto: 'Auto Insurance',
                    disability: 'Long-Term Disability',
                    health: 'Health Insurance',
                  };
                  setLabel(names[e.target.value] ?? 'Insurance Policy');
                }}
              >
                <option value="term_life">Term Life</option>
                <option value="umbrella">Umbrella Liability</option>
                <option value="home_renters">Homeowners / Renters</option>
                <option value="auto">Auto</option>
                <option value="disability">Disability</option>
                <option value="health">Health</option>
              </Select>
              <TextInput label="Label" required value={label} onChange={(e) => setLabel(e.target.value)} />
              <TextInput label="Carrier / Provider" placeholder="e.g. Chubb, Haven Life" value={provider} onChange={(e) => setProvider(e.target.value)} />
              <div className="grid grid-cols-2 gap-3">
                <CurrencyInput label="Coverage Limit" placeholder="0" value={coverageInput} onValueChange={setCoverageInput} />
                <CurrencyInput label="Annual Premium" placeholder="0" value={premiumInput} onValueChange={setPremiumInput} />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Renewal Date (optional)</label>
                <DatePicker
                  value={renewalDate}
                  onChange={setRenewalDate}
                  ariaLabel="Renewal Date"
                  allowClear
                  className="w-full"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setModalOpen(false)}>Cancel</Button>
                <Button type="submit" variant="primary" size="sm" loading={createPolicy.isPending}>Save Policy</Button>
              </div>
            </form>
          </div>
        </div>
      )}

      <DocumentPreviewModal documentId={previewDocId} onClose={() => setPreviewDocId(null)} />
    </div>
  );
}
