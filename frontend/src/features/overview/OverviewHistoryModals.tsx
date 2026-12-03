import type { FormEvent } from 'react';
import { X } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { TextInput } from '../../components/ui/TextInput';

interface HistoricalPointModalProps {
  open: boolean;
  onClose: () => void;
  histDate: string;
  onHistDateChange: (v: string) => void;
  histAssets: string;
  onHistAssetsChange: (v: string) => void;
  histLiabilities: string;
  onHistLiabilitiesChange: (v: string) => void;
  histNote: string;
  onHistNoteChange: (v: string) => void;
  histError: string | null;
  pending: boolean;
  onSubmit: (e: FormEvent) => void;
}

export function HistoricalPointModal({
  open,
  onClose,
  histDate,
  onHistDateChange,
  histAssets,
  onHistAssetsChange,
  histLiabilities,
  onHistLiabilitiesChange,
  histNote,
  onHistNoteChange,
  histError,
  pending,
  onSubmit,
}: HistoricalPointModalProps) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Log Historical Net Worth Point"
    >
      <div
        className="w-full max-w-md rounded-[14px] border p-5 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold">Log Historical Wealth Point</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1 cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        {histError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {histError}
          </div>
        )}
        <form onSubmit={onSubmit} className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1">Snapshot Date</label>
            <DatePicker
              value={histDate}
              onChange={onHistDateChange}
              ariaLabel="Snapshot Date"
              required
              className="w-full"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <CurrencyInput
              label="Total Assets"
              placeholder="0"
              value={histAssets}
              onValueChange={onHistAssetsChange}
            />
            <CurrencyInput
              label="Total Liabilities"
              placeholder="0"
              value={histLiabilities}
              onValueChange={onHistLiabilitiesChange}
            />
          </div>
          <TextInput
            label="Note (optional)"
            placeholder="e.g. Year-end 2024"
            value={histNote}
            onChange={(e) => onHistNoteChange(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={pending}>
              Save Point
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

interface WealthStartDateModalProps {
  open: boolean;
  onClose: () => void;
  wealthStartDateInput: string;
  onWealthStartDateChange: (v: string) => void;
  startingNwInput: string;
  onStartingNwChange: (v: string) => void;
  startDateError: string | null;
  pending: boolean;
  onSubmit: (e: FormEvent) => void;
}

export function WealthStartDateModal({
  open,
  onClose,
  wealthStartDateInput,
  onWealthStartDateChange,
  startingNwInput,
  onStartingNwChange,
  startDateError,
  pending,
  onSubmit,
}: WealthStartDateModalProps) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Wealth Creation Start Date"
    >
      <div
        className="w-full max-w-md rounded-[14px] border p-5 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <h3 className="text-base font-semibold">Wealth Creation Start Date</h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close start date modal"
            className="p-1 rounded cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Normalize your historical Net Worth curve from when you began building wealth,
          eliminating artificial $0 cliffs for newly linked accounts.
        </p>
        {startDateError && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {startDateError}
          </div>
        )}
        <form onSubmit={onSubmit} className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1" htmlFor="wealth-start-date-input">
              Start Date
            </label>
            <DatePicker
              id="wealth-start-date-input"
              value={wealthStartDateInput}
              onChange={onWealthStartDateChange}
              ariaLabel="Start Date"
              allowClear
              className="w-full"
            />
          </div>
          <CurrencyInput
            label="Starting Net Worth"
            placeholder="0"
            value={startingNwInput}
            onValueChange={onStartingNwChange}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={pending}>
              Save Start Date
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
