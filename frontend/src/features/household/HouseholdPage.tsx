import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { GitMerge, Pencil, Plus, Shield, Trash2, Upload, UserPlus, Users, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import {
  AccountsListResponseSchema,
  AddHouseholdMemberResponseSchema,
  DemographicsResponseSchema,
  HouseholdSummaryResponseSchema,
  JointCandidatesResponseSchema,
  MergeJointResponseSchema,
  type AuthMeResponse,
  type HouseholdMemberDTO,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { MemberAvatar } from '../../components/ui/MemberAvatar';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { NumberInput } from '../../components/ui/NumberInput';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { formatMinorToInputString, parseAmountToMinor } from '../../lib/money';

const AVATAR_COLORS = ['#4f46e5', '#0ea5e9', '#8b5cf6', '#059669', '#d97706', '#e11d48'] as const;

export function HouseholdPage({ session }: { session: AuthMeResponse }) {
  const scope = useUiStore((s) => s.scope);
  const queryClient = useQueryClient();

  const [showAddPartner, setShowAddPartner] = useState(false);
  const [partnerName, setPartnerName] = useState('');
  const [partnerEmail, setPartnerEmail] = useState('');
  const [partnerPassphrase, setPartnerPassphrase] = useState('');
  const [partnerError, setPartnerError] = useState<string | null>(null);
  const [partnerSuccess, setPartnerSuccess] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ['household', 'summary'],
    queryFn: () =>
      apiRequest('/api/v1/household/summary', { schema: HouseholdSummaryResponseSchema }),
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
  });

  const candidatesQuery = useQuery({
    queryKey: ['accounts', 'joint-candidates'],
    queryFn: () =>
      apiRequest('/api/v1/accounts/joint-candidates', {
        schema: JointCandidatesResponseSchema,
      }),
  });

  const demographicsQuery = useQuery({
    queryKey: ['household', 'demographics'],
    queryFn: () =>
      apiRequest('/api/v1/household/demographics', { schema: DemographicsResponseSchema }),
  });

  const [partnerBirthYears, setPartnerBirthYears] = useState<Record<string, string>>({});
  const [dependentsDraft, setDependentsDraft] = useState<
    { id?: string | undefined; name: string; birth_year: string; relationship: string }[]
  >([]);
  const [demoStatus, setDemoStatus] = useState<string | null>(null);
  const [editingDemographics, setEditingDemographics] = useState(false);

  // Rich Profile Editor state (v0.10.0)
  const [editingMember, setEditingMember] = useState<HouseholdMemberDTO | null>(null);
  const [profName, setProfName] = useState('');
  const [profColor, setProfColor] = useState('#4f46e5');
  const [profAvatar, setProfAvatar] = useState<string | null>(null);
  const [profBirthYear, setProfBirthYear] = useState('');
  const [profEmpStatus, setProfEmpStatus] = useState('employed');
  const [profEmployer, setProfEmployer] = useState('');
  const [profTitle, setProfTitle] = useState('');
  const [profComp, setProfComp] = useState('');
  const [profRetireAge, setProfRetireAge] = useState('');
  const [profNotes, setProfNotes] = useState('');
  const [profError, setProfError] = useState<string | null>(null);

  const openProfileEditor = (m: HouseholdMemberDTO) => {
    setEditingMember(m);
    setProfName(m.display_name);
    setProfColor(m.avatar_color ?? '#4f46e5');
    setProfAvatar(m.avatar_data_url ?? null);
    setProfBirthYear(m.birth_year ? String(m.birth_year) : '');
    setProfEmpStatus(m.employment_status ?? 'employed');
    setProfEmployer(m.employer_name ?? '');
    setProfTitle(m.job_title ?? '');
    setProfComp(
      m.annual_compensation_minor
        ? formatCurrencyInputDisplay(formatMinorToInputString(m.annual_compensation_minor))
        : '',
    );
    setProfRetireAge(m.target_retirement_age ? String(m.target_retirement_age) : '');
    setProfNotes(m.notes ?? '');
    setProfError(null);
  };

  const handleAvatarFile = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setProfError(null);
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      setProfError('Avatar must be a PNG, JPEG, or WebP image (SVG is not allowed).');
      return;
    }
    if (file.size > 512 * 1024) {
      setProfError('Avatar image must be 512 KB or smaller.');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        setProfAvatar(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const saveProfile = useMutation({
    mutationFn: ({ userId, body }: { userId: string; body: Record<string, unknown> }) =>
      apiRequest(`/api/v1/household/members/${userId}/profile`, {
        method: 'PATCH',
        body,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['household'] });
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['auth', 'me'] });
      setEditingMember(null);
      setProfError(null);
    },
    onError: (err) => {
      setProfError(err instanceof ApiError ? err.message : 'Failed to update profile.');
    },
  });

  const handleSaveProfile = (e: FormEvent) => {
    e.preventDefault();
    if (!editingMember) return;
    setProfError(null);
    const compMinor = profComp.trim() ? parseAmountToMinor(profComp, 'USD') : null;
    saveProfile.mutate({
      userId: editingMember.id,
      body: {
        display_name: profName.trim(),
        avatar_color: profColor,
        avatar_data_url: profAvatar ?? '',
        birth_year: profBirthYear.trim() ? Number(profBirthYear) : null,
        employment_status: profEmpStatus || null,
        employer_name: profEmployer.trim() || null,
        job_title: profTitle.trim() || null,
        annual_compensation_minor: compMinor,
        target_retirement_age: profRetireAge.trim() ? Number(profRetireAge) : null,
        notes: profNotes.trim() || null,
      },
    });
  };

  useEffect(() => {
    const d = demographicsQuery.data;
    if (!d) return;
    const map: Record<string, string> = {};
    for (const p of d.partner_ages) {
      map[p.user_id] = p.birth_year ? String(p.birth_year) : '';
    }
    setPartnerBirthYears(map);
    setDependentsDraft(
      d.dependents.map((dep) => ({
        id: dep.id,
        name: dep.name,
        birth_year: String(dep.birth_year),
        relationship: dep.relationship,
      })),
    );
  }, [demographicsQuery.data]);

  const saveDemographics = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/household/demographics', {
        method: 'PUT',
        body,
        schema: DemographicsResponseSchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['household'] });
      void queryClient.invalidateQueries({ queryKey: ['tax'] });
      setDemoStatus('Saved partner ages & dependents.');
      setEditingDemographics(false);
    },
  });

  const addPartner = useMutation({
    mutationFn: (body: { display_name: string; email: string; passphrase: string }) =>
      apiRequest('/api/v1/household/members', {
        method: 'POST',
        body: { ...body, role: 'partner' },
        schema: AddHouseholdMemberResponseSchema,
      }),
    onSuccess: (res) => {
      void queryClient.invalidateQueries({ queryKey: ['household'] });
      setPartnerName('');
      setPartnerEmail('');
      setPartnerPassphrase('');
      setPartnerError(null);
      setPartnerSuccess(`Enrolled ${res.member.display_name} with an independent vault passphrase slot.`);
      setShowAddPartner(false);
    },
    onError: (err) => {
      setPartnerError(err instanceof ApiError ? err.message : 'Failed to enroll partner.');
    },
  });

  const mergeJoint = useMutation({
    mutationFn: (body: { primary_account_id: string; duplicate_account_id: string }) =>
      apiRequest('/api/v1/accounts/merge-joint', {
        method: 'POST',
        body,
        schema: MergeJointResponseSchema,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['accounts'] });
      void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
      void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    },
  });

  const handleAddPartner = (e: FormEvent) => {
    e.preventDefault();
    setPartnerError(null);
    setPartnerSuccess(null);
    if (partnerPassphrase.length < 8) {
      setPartnerError('Partner passphrase must be at least 8 characters.');
      return;
    }
    addPartner.mutate({
      display_name: partnerName.trim(),
      email: partnerEmail.trim(),
      passphrase: partnerPassphrase,
    });
  };

  const members = summaryQuery.data?.members ?? [];
  const candidates = candidatesQuery.data?.candidates ?? [];

  return (
    <div className="space-y-5">
      {/* Household Header & Members */}
      <section
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Users className="h-5 w-5" style={{ color: 'var(--scope-household)' }} />
            <div>
              <h2 className="text-[15px] font-semibold">
                {summaryQuery.data?.household.name ?? session.household.name}
              </h2>
              <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                Signed in as {session.user.display_name} ({session.user.email})
              </p>
            </div>
          </div>

          <button
            type="button"
            data-testid="add-partner-btn"
            onClick={() => setShowAddPartner((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-[10px] px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
            style={{ backgroundColor: 'var(--brand-primary)' }}
          >
            <UserPlus className="h-3.5 w-3.5" />
            <span>Add Partner</span>
          </button>
        </div>

        {partnerSuccess && (
          <div
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            {partnerSuccess}
          </div>
        )}

        {members.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {members.map((m) => (
              <div
                key={m.id}
                className="rounded-xl border p-3.5 flex items-start justify-between gap-3 text-xs"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex items-start gap-3 min-w-0">
                  <MemberAvatar
                    displayName={m.display_name}
                    avatarDataUrl={m.avatar_data_url}
                    avatarColor={m.avatar_color}
                    size="md"
                  />
                  <div className="min-w-0 space-y-0.5">
                    <div className="font-semibold text-sm truncate">{m.display_name}</div>
                    <div className="truncate" style={{ color: 'var(--text-muted)' }}>
                      {m.email}
                    </div>
                    {(m.job_title || m.employer_name) && (
                      <div style={{ color: 'var(--text-secondary)' }}>
                        {[m.job_title, m.employer_name].filter(Boolean).join(' · ')}
                      </div>
                    )}
                    {(m.annual_compensation_minor != null || m.target_retirement_age != null) && (
                      <div style={{ color: 'var(--text-muted)' }}>
                        {m.annual_compensation_minor != null && (
                          <>
                            Comp:{' '}
                            <SensitiveValue
                              kind="money"
                              amountMinor={m.annual_compensation_minor}
                              showCents={false}
                            />
                          </>
                        )}
                        {m.annual_compensation_minor != null && m.target_retirement_age != null && ' · '}
                        {m.target_retirement_age != null && `Retire @ ${m.target_retirement_age}`}
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1.5 shrink-0">
                  <div className="flex items-center gap-1">
                    <span
                      className="rounded-full px-2 py-0.5 text-[11px] font-medium capitalize"
                      style={{
                        backgroundColor: 'var(--bg-surface-subtle)',
                        color: 'var(--text-secondary)',
                      }}
                    >
                      {m.role}
                    </span>
                    {m.id === session.user.id && (
                      <span
                        className="rounded-full px-2 py-0.5 text-[11px] font-medium"
                        style={{
                          backgroundColor: 'var(--scope-partner-a-bg)',
                          color: 'var(--scope-partner-a)',
                        }}
                      >
                        Active
                      </span>
                    )}
                  </div>
                  {m.id === session.user.id && (
                    <button
                      type="button"
                      data-testid="edit-own-profile-btn"
                      onClick={() => openProfileEditor(m)}
                      className="inline-flex items-center gap-1 text-[11px] font-medium cursor-pointer"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      <Pencil className="h-3 w-3" />
                      <span>Edit Profile</span>
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {showAddPartner && (
          <form
            onSubmit={handleAddPartner}
            className="rounded-xl border p-4 space-y-3"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="text-xs font-semibold">
              Enroll Partner (Independent Argon2id Vault Slot)
            </div>
            {partnerError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {partnerError}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input
                type="text"
                required
                placeholder="Partner Name (e.g. Sam)"
                value={partnerName}
                onChange={(e) => setPartnerName(e.target.value)}
                className="rounded-lg border px-3 py-2 text-xs"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
              />
              <input
                type="email"
                required
                placeholder="sam@local.fin"
                value={partnerEmail}
                onChange={(e) => setPartnerEmail(e.target.value)}
                className="rounded-lg border px-3 py-2 text-xs"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
              />
              <input
                type="password"
                required
                placeholder="Partner Passphrase (8+ chars)"
                value={partnerPassphrase}
                onChange={(e) => setPartnerPassphrase(e.target.value)}
                className="rounded-lg border px-3 py-2 text-xs"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowAddPartner(false)}
                className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={addPartner.isPending}
                className="rounded-lg px-4 py-1.5 text-xs font-semibold text-white cursor-pointer"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                {addPartner.isPending ? 'Enrolling…' : 'Create Partner Login'}
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Joint Duplicate Detection Banner */}
      {candidates.length > 0 && (
        <section
          className="rounded-[14px] border p-5 space-y-3"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--scope-household)',
          }}
        >
          <div className="flex items-center gap-2 text-sm font-semibold">
            <GitMerge className="h-4 w-4" style={{ color: 'var(--scope-household)' }} />
            <span>Potential Duplicate Joint Accounts ({candidates.length})</span>
          </div>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Only Household-visible accounts are compared. Merge matching feeds so shared accounts
            are counted once.
          </p>
          <div className="space-y-2">
            {candidates.map((c) => (
              <div
                key={`${c.primary_account.id}-${c.duplicate_account.id}`}
                className="rounded-xl border p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
                style={{ borderColor: 'var(--border-subtle)' }}
              >
                <div>
                  <div className="font-medium">
                    {c.primary_account.name} ↔ {c.duplicate_account.name}
                  </div>
                  <div style={{ color: 'var(--text-muted)' }}>{c.match_reason}</div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    mergeJoint.mutate({
                      primary_account_id: c.primary_account.id,
                      duplicate_account_id: c.duplicate_account.id,
                    })
                  }
                  className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
                  style={{ backgroundColor: 'var(--scope-household)' }}
                >
                  Merge as Joint Account
                </button>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Family & Dependents */}
      <section
        data-testid="household-demographics-section"
        className="rounded-[14px] border p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-[15px] font-semibold">Family &amp; Dependents</h3>
            <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              Used for tax credits &amp; retirement modeling.
            </p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {!editingDemographics && (
              <button
                type="button"
                data-testid="edit-demographics-btn"
                onClick={() => setEditingDemographics(true)}
                className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer whitespace-nowrap"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
              >
                <span>Edit</span>
              </button>
            )}
            <button
              type="button"
              data-testid="add-dependent-btn"
              onClick={() => {
                setEditingDemographics(true);
                setDependentsDraft((prev) => [
                  ...prev,
                  { name: '', birth_year: '2022', relationship: 'child' },
                ]);
              }}
              className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer whitespace-nowrap"
              style={{ borderColor: 'var(--border-subtle)', color: 'var(--brand-primary)' }}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>+ Add</span>
            </button>
          </div>
        </div>

        {demoStatus && (
          <div
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            {demoStatus}
          </div>
        )}

        {!editingDemographics ? (
          <div className="divide-y text-xs" style={{ borderColor: 'var(--border-subtle)' }}>
            {(demographicsQuery.data?.partner_ages ?? []).map((p) => (
              <div key={p.user_id} className="py-2.5 flex items-center justify-between gap-2">
                <span className="font-medium truncate">{p.display_name}</span>
                <span className="tabular-nums shrink-0" style={{ color: 'var(--text-secondary)' }}>
                  {p.age != null ? `Age ${p.age}` : 'Age —'}
                  {p.birth_year ? ` · Born ${p.birth_year}` : ''}
                </span>
              </div>
            ))}
            {(demographicsQuery.data?.dependents ?? []).map((dep) => (
              <div key={dep.id} className="py-2.5 flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-medium truncate">{dep.name}</span>
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] capitalize shrink-0"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                  >
                    {dep.relationship}
                  </span>
                </div>
                <span className="tabular-nums shrink-0" style={{ color: 'var(--text-secondary)' }}>
                  {dep.age != null ? `Age ${dep.age}` : 'Age —'} · Born {dep.birth_year}
                </span>
              </div>
            ))}
            {(demographicsQuery.data?.dependents?.length ?? 0) === 0 && (
              <div className="py-2.5 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                No dependents added yet.
              </div>
            )}
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setDemoStatus(null);
              saveDemographics.mutate({
                partner_ages: Object.entries(partnerBirthYears)
                  .filter(([, yr]) => yr.trim() !== '')
                  .map(([user_id, yr]) => ({ user_id, birth_year: Number(yr) })),
                dependents: dependentsDraft
                  .filter((d) => d.name.trim() !== '')
                  .map((d) => ({
                    ...(d.id ? { id: d.id } : {}),
                    name: d.name.trim(),
                    birth_year: Number(d.birth_year) || 2022,
                    relationship: d.relationship,
                  })),
              });
            }}
            className="space-y-3"
          >
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {(demographicsQuery.data?.partner_ages ?? []).map((p) => (
                <div key={p.user_id}>
                  <label className="block text-xs font-medium mb-1">
                    {p.display_name} Birth Year {p.age != null ? `(Age ${p.age})` : ''}
                  </label>
                  <input
                    type="number"
                    min={1920}
                    max={2026}
                    placeholder="1990"
                    value={partnerBirthYears[p.user_id] ?? ''}
                    onChange={(e) =>
                      setPartnerBirthYears((prev) => ({ ...prev, [p.user_id]: e.target.value }))
                    }
                    className="w-full rounded-lg border px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                    style={{ borderColor: 'var(--border-strong)' }}
                  />
                </div>
              ))}
            </div>

            {dependentsDraft.map((dep, idx) => (
              <div
                key={idx}
                className="rounded-xl border p-3 space-y-2"
                style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold" style={{ color: 'var(--text-secondary)' }}>
                    Dependent #{idx + 1}
                  </span>
                  <button
                    type="button"
                    aria-label="Remove dependent"
                    onClick={() => setDependentsDraft((prev) => prev.filter((_, i) => i !== idx))}
                    className="inline-flex items-center gap-1 text-[11px] cursor-pointer"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3 w-3" />
                    <span>Remove</span>
                  </button>
                </div>
                <input
                  type="text"
                  placeholder="Dependent Name"
                  value={dep.name}
                  onChange={(e) =>
                    setDependentsDraft((prev) =>
                      prev.map((d, i) => (i === idx ? { ...d, name: e.target.value } : d)),
                    )
                  }
                  className="w-full rounded-lg border px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                />
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    max={new Date().getFullYear()}
                    placeholder="Birth Year"
                    value={dep.birth_year}
                    onChange={(e) =>
                      setDependentsDraft((prev) =>
                        prev.map((d, i) => (i === idx ? { ...d, birth_year: e.target.value } : d)),
                      )
                    }
                    className="w-full rounded-lg border px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  />
                  <select
                    value={dep.relationship}
                    onChange={(e) =>
                      setDependentsDraft((prev) =>
                        prev.map((d, i) => (i === idx ? { ...d, relationship: e.target.value } : d)),
                      )
                    }
                    className="w-full rounded-lg border px-2 py-1.5 text-xs text-slate-900 dark:text-slate-100"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  >
                    <option value="child">Child</option>
                    <option value="dependent">Dependent</option>
                  </select>
                </div>
              </div>
            ))}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setEditingDemographics(false)}
                className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
              >
                Cancel
              </button>
              <button
                type="submit"
                data-testid="save-demographics-btn"
                className="rounded-lg px-4 py-1.5 text-xs font-semibold text-white cursor-pointer"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                Save
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Household Accounts */}
      <section
        className="rounded-[14px] border p-5 space-y-3"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <h3 className="text-[15px] font-semibold">Household Accounts</h3>
        <div className="divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
          {(accountsQuery.data?.accounts ?? []).map((acct) => {
            const ownershipLabel =
              acct.ownership_scope === 'shared'
                ? 'Joint'
                : acct.visibility === 'private'
                  ? 'Private'
                  : 'Shared';
            return (
              <div key={acct.id} className="py-2.5 flex items-center justify-between gap-2 text-sm min-w-0">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-medium truncate">{acct.name}</span>
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] font-medium shrink-0"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                  >
                    {ownershipLabel}
                  </span>
                </div>
                <div
                  className="font-semibold tabular-nums shrink-0"
                  style={{ color: acct.is_liability ? 'var(--fin-loss)' : undefined }}
                >
                  <SensitiveValue
                    kind="money"
                    amountMinor={
                      acct.is_liability
                        ? -Math.abs(acct.current_balance_minor)
                        : acct.current_balance_minor
                    }
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Member Profile Editor Modal (v0.10.0) */}
      {editingMember && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Edit Member Profile"
        >
          <div
            className="w-full max-w-lg max-h-[90vh] overflow-y-auto rounded-[14px] border p-6 space-y-4"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
              boxShadow: 'var(--shadow-popover)',
            }}
          >
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold">Edit Your Profile</h2>
              <button
                type="button"
                onClick={() => setEditingMember(null)}
                aria-label="Close modal"
                className="p-1 cursor-pointer"
                style={{ color: 'var(--text-muted)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {profError && (
              <div
                role="alert"
                className="rounded-lg px-3 py-2 text-xs font-medium"
                style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
              >
                {profError}
              </div>
            )}

            <form onSubmit={handleSaveProfile} className="space-y-4">
              <div className="flex items-center gap-4">
                <MemberAvatar
                  displayName={profName || editingMember.display_name}
                  avatarDataUrl={profAvatar}
                  avatarColor={profColor}
                  size="lg"
                />
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <label
                      className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                      style={{ borderColor: 'var(--border-strong)' }}
                    >
                      <Upload className="h-3.5 w-3.5" />
                      <span>Upload Photo</span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={handleAvatarFile}
                      />
                    </label>
                    {profAvatar && (
                      <Button variant="ghost" size="sm" onClick={() => setProfAvatar(null)}>
                        Remove
                      </Button>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {AVATAR_COLORS.map((hex) => (
                      <button
                        key={hex}
                        type="button"
                        aria-label={`Select accent color ${hex}`}
                        onClick={() => setProfColor(hex)}
                        className="h-5 w-5 rounded-full cursor-pointer border-2"
                        style={{
                          backgroundColor: hex,
                          borderColor: profColor === hex ? 'var(--text-primary)' : 'transparent',
                        }}
                      />
                    ))}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <TextInput
                  label="Display Name"
                  required
                  value={profName}
                  onChange={(e) => setProfName(e.target.value)}
                />
                <NumberInput
                  label="Birth Year"
                  min={1920}
                  max={2026}
                  value={profBirthYear}
                  onChange={(e) => setProfBirthYear(e.target.value)}
                />
                <CurrencyInput
                  label="Annual Compensation"
                  placeholder="0"
                  value={profComp}
                  onValueChange={setProfComp}
                />
                <NumberInput
                  label="Target Retirement Age"
                  min={30}
                  max={100}
                  value={profRetireAge}
                  onChange={(e) => setProfRetireAge(e.target.value)}
                />
              </div>

              <details className="rounded-xl border p-3" style={{ borderColor: 'var(--border-subtle)' }}>
                <summary className="text-xs font-medium cursor-pointer" style={{ color: 'var(--text-secondary)' }}>
                  Work &amp; notes (optional)
                </summary>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-3">
                  <Select
                    label="Employment Status"
                    value={profEmpStatus}
                    onChange={(e) => setProfEmpStatus(e.target.value)}
                  >
                    <option value="employed">Employed</option>
                    <option value="self_employed">Self-Employed</option>
                    <option value="business_owner">Business Owner</option>
                    <option value="retired">Retired</option>
                    <option value="student">Student</option>
                    <option value="other">Other</option>
                  </Select>
                  <TextInput
                    label="Employer"
                    placeholder="Acme Corp"
                    value={profEmployer}
                    onChange={(e) => setProfEmployer(e.target.value)}
                  />
                  <TextInput
                    label="Job Title"
                    placeholder="Staff Engineer"
                    value={profTitle}
                    onChange={(e) => setProfTitle(e.target.value)}
                  />
                  <TextInput
                    label="Notes"
                    placeholder="Optional bio or goals"
                    value={profNotes}
                    onChange={(e) => setProfNotes(e.target.value)}
                  />
                </div>
              </details>

              <div className="flex justify-end gap-2 pt-2">
                <Button variant="secondary" size="sm" onClick={() => setEditingMember(null)}>
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  loading={saveProfile.isPending}
                  data-testid="save-member-profile-btn"
                >
                  Save Profile
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
