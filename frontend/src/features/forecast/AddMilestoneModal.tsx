import { useEffect, useState, type FormEvent } from 'react';
import { ChevronDown, X } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { NumberInput } from '../../components/ui/NumberInput';
import { TextInput } from '../../components/ui/TextInput';
import { parseAmountToMinor } from '../../lib/money';

export type MilestoneCategory = 'retirement' | 'home' | 'college_529' | 'sabbatical' | 'custom';

export interface MilestoneCreatePayload {
  title: string;
  target_year: number;
  category: MilestoneCategory;
  target_amount_minor: number;
  impact_minor: number;
  linked_person_name: string | null;
}

const PRESETS: Array<{
  category: MilestoneCategory;
  emoji: string;
  label: string;
  defaultTitle: string;
  offsetYears: number;
}> = [
  { category: 'retirement', emoji: '🏖️', label: 'Retirement', defaultTitle: 'Retirement', offsetYears: 15 },
  { category: 'home', emoji: '🏡', label: 'Home Purchase', defaultTitle: 'Home Purchase', offsetYears: 5 },
  { category: 'college_529', emoji: '🎓', label: 'College 529', defaultTitle: 'College 529', offsetYears: 15 },
  { category: 'sabbatical', emoji: '✈️', label: 'Sabbatical', defaultTitle: 'Sabbatical', offsetYears: 3 },
  { category: 'custom', emoji: '🎯', label: 'Custom', defaultTitle: '', offsetYears: 10 },
];

const PRESET_DEFAULT_TITLES = new Set(
  PRESETS.map((p) => p.defaultTitle).filter(Boolean),
);

interface AddMilestoneModalProps {
  open: boolean;
  baseYear: number;
  initialPreset?: MilestoneCategory | null;
  isSubmitting?: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (payload: MilestoneCreatePayload) => void;
}

export function AddMilestoneModal({
  open,
  baseYear,
  initialPreset = null,
  isSubmitting = false,
  error = null,
  onClose,
  onSubmit,
}: AddMilestoneModalProps) {
  const [category, setCategory] = useState<MilestoneCategory>('retirement');
  const [title, setTitle] = useState('');
  const [targetYear, setTargetYear] = useState(() => String(baseYear + 15));
  const [targetAmount, setTargetAmount] = useState('');
  const [moreOptionsOpen, setMoreOptionsOpen] = useState(false);
  const [person, setPerson] = useState('');
  const [impactAmount, setImpactAmount] = useState('');

  useEffect(() => {
    if (!open) return;
    const preset = PRESETS.find((p) => p.category === (initialPreset ?? 'retirement')) ?? PRESETS[0]!;
    setCategory(preset.category);
    setTitle(initialPreset ? preset.defaultTitle : '');
    setTargetYear(String(baseYear + preset.offsetYears));
    setTargetAmount('');
    setImpactAmount('');
    setPerson('');
    setMoreOptionsOpen(false);
  }, [open, initialPreset, baseYear]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSelectPreset = (preset: (typeof PRESETS)[number]) => {
    setCategory(preset.category);
    setTargetYear(String(baseYear + preset.offsetYears));
    if (!title.trim() || PRESET_DEFAULT_TITLES.has(title.trim())) {
      setTitle(preset.defaultTitle);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim() || isSubmitting) return;
    onSubmit({
      title: title.trim(),
      target_year: Number(targetYear) || baseYear + 10,
      category,
      target_amount_minor: parseAmountToMinor(targetAmount || '0', 'USD') ?? 0,
      impact_minor: parseAmountToMinor(impactAmount || '0', 'USD') ?? 0,
      linked_person_name: person.trim() || null,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50 sm:p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Add Life Milestone"
        data-testid="add-milestone-modal"
        className="w-full sm:max-w-md rounded-t-2xl sm:rounded-2xl border p-5 space-y-4 shadow-xl max-h-[90dvh] overflow-y-auto"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
        }}
      >
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-base font-semibold">Add Life Milestone</h3>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="p-1.5 rounded-lg cursor-pointer hover:bg-black/5"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* One-tap Preset Chips */}
        <div className="flex flex-wrap gap-1.5">
          {PRESETS.map((p) => {
            const active = category === p.category;
            return (
              <button
                key={p.category}
                type="button"
                data-testid={`milestone-preset-${p.category}`}
                onClick={() => handleSelectPreset(p)}
                className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium cursor-pointer transition-colors"
                style={{
                  borderColor: active ? 'var(--brand-primary)' : 'var(--border-subtle)',
                  backgroundColor: active ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                  color: active ? 'var(--brand-primary)' : 'var(--text-secondary)',
                }}
              >
                <span>{p.emoji}</span>
                <span>{p.label}</span>
              </button>
            );
          })}
        </div>

        {(category === 'retirement' || category === 'sabbatical') && (
          <div
            data-testid="milestone-smart-callout"
            className="rounded-lg px-3 py-2 text-[11px] leading-relaxed"
            style={{
              backgroundColor: 'var(--brand-subtle)',
              color: 'var(--brand-primary)',
            }}
          >
            {category === 'retirement'
              ? `Automatically turns off W-2 income & contributions after ${targetYear || 'target year'} and models living-expense drawdown.`
              : `Automatically pauses W-2 savings contributions during ${targetYear || 'target year'} and resumes the year after.`}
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

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <TextInput
            label="Title"
            required
            autoFocus
            placeholder="e.g. Early Retirement"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />

          <div className="space-y-1.5">
            <NumberInput
              label="Target Year"
              required
              value={targetYear}
              onChange={(e) => setTargetYear(e.target.value)}
            />
            <div className="flex flex-wrap gap-1.5">
              {[3, 5, 10, 20].map((offset) => {
                const yr = String(baseYear + offset);
                const active = targetYear === yr;
                return (
                  <button
                    key={offset}
                    type="button"
                    onClick={() => setTargetYear(yr)}
                    className="rounded-full border px-2.5 py-0.5 text-[11px] font-medium cursor-pointer"
                    style={{
                      borderColor: active ? 'var(--brand-primary)' : 'var(--border-subtle)',
                      backgroundColor: active ? 'var(--brand-subtle)' : 'var(--bg-surface-subtle)',
                      color: active ? 'var(--brand-primary)' : 'var(--text-secondary)',
                    }}
                  >
                    +{offset}y ({yr})
                  </button>
                );
              })}
            </div>
          </div>

          <CurrencyInput
            label="Target Net Worth / Goal Amount"
            placeholder="e.g. 2,500,000"
            value={targetAmount}
            onValueChange={setTargetAmount}
          />

          <div className="pt-1">
            <button
              type="button"
              data-testid="milestone-more-options-toggle"
              aria-expanded={moreOptionsOpen}
              onClick={() => setMoreOptionsOpen((v) => !v)}
              className="inline-flex items-center gap-1 text-xs font-medium cursor-pointer"
              style={{ color: 'var(--text-secondary)' }}
            >
              <span>More options</span>
              <ChevronDown
                className={`h-3.5 w-3.5 transition-transform ${moreOptionsOpen ? 'rotate-180' : ''}`}
              />
            </button>

            {moreOptionsOpen && (
              <div
                className="mt-2.5 rounded-xl border p-3 space-y-3"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <TextInput
                  label="Person (optional)"
                  placeholder="e.g. Jordan"
                  value={person}
                  onChange={(e) => setPerson(e.target.value)}
                />
                <div className="space-y-1">
                  <CurrencyInput
                    label="One-Time Impact"
                    placeholder="e.g. -150,000"
                    value={impactAmount}
                    onValueChange={setImpactAmount}
                  />
                  <p className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                    Models a one-time cash outflow or windfall in that year.
                  </p>
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              loading={isSubmitting}
              disabled={!title.trim()}
              data-testid="add-milestone-btn"
            >
              Add Milestone
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
