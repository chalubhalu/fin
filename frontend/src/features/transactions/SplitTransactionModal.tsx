import { useMemo, useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Plus, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { formatMinorToInputString, parseAmountToMinor } from '../../lib/money';
import {
  TransactionSplitResponseSchema,
  type CategoryDTO,
  type TransactionDTO,
} from '../../types/api';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

interface SplitDraftRow {
  key: string;
  amountInput: string;
  categoryId: string;
  notes: string;
}

export function SplitTransactionModal({
  tx,
  categories,
  onClose,
  onSplitSuccess,
}: {
  tx: TransactionDTO;
  categories: CategoryDTO[];
  onClose: () => void;
  onSplitSuccess: () => void;
}) {
  const sign = tx.amount_minor < 0 ? -1 : 1;
  const totalAbsMinor = Math.abs(tx.amount_minor);

  const [rows, setRows] = useState<SplitDraftRow[]>(() => {
    const half = Math.floor(totalAbsMinor / 2);
    const rem = totalAbsMinor - half;
    return [
      {
        key: 'row-1',
        amountInput: formatMinorToInputString(half, tx.currency),
        categoryId: tx.category_id ?? '',
        notes: tx.notes ?? '',
      },
      {
        key: 'row-2',
        amountInput: formatMinorToInputString(rem, tx.currency),
        categoryId: '',
        notes: '',
      },
    ];
  });
  const [error, setError] = useState<string | null>(null);

  const parsedAmounts = useMemo(
    () =>
      rows.map((r) => {
        const raw = parseAmountToMinor(r.amountInput, tx.currency);
        return raw === null ? null : Math.abs(raw);
      }),
    [rows, tx.currency],
  );

  const allocatedAbsMinor = parsedAmounts.reduce<number>((sum, amt) => sum + (amt ?? 0), 0);
  const remainingAbsMinor = totalAbsMinor - allocatedAbsMinor;
  const allRowsPositive = parsedAmounts.every((amt) => amt !== null && amt > 0);
  const canSubmit = rows.length >= 2 && allRowsPositive && remainingAbsMinor === 0;

  const splitMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/transactions/${encodeURIComponent(tx.id)}/split`, {
        method: 'POST',
        body: {
          splits: rows.map((r, idx) => ({
            amount_minor: (parsedAmounts[idx] ?? 0) * sign,
            category_id: r.categoryId || null,
            notes: r.notes.trim() || null,
          })),
        },
        schema: TransactionSplitResponseSchema,
      }),
    onSuccess: () => {
      onSplitSuccess();
      onClose();
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : 'Failed to split transaction.');
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!canSubmit) {
      setError('Each split must be greater than $0.00 and sum to the exact transaction total.');
      return;
    }
    splitMutation.mutate();
  };

  return (
    <div
      data-testid="split-tx-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Split Transaction"
    >
      <div
        className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-[14px] border p-5 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold">Split Transaction</h2>
            <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>
              {tx.merchant_normalized ?? tx.merchant_raw} · {tx.posted_date} · Total{' '}
              <strong className="tabular-nums">
                <SensitiveValue kind="money" amountMinor={tx.amount_minor} currency={tx.currency} signed />
              </strong>
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close split modal"
            className="p-1 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div
          data-testid="split-remaining-display"
          className="rounded-xl border px-3 py-2 flex items-center justify-between text-xs font-medium tabular-nums"
          style={{
            borderColor: remainingAbsMinor === 0 ? 'var(--fin-gain)' : 'var(--status-error)',
            backgroundColor: remainingAbsMinor === 0 ? 'var(--fin-gain-bg)' : 'var(--status-error-bg)',
            color: remainingAbsMinor === 0 ? 'var(--fin-gain)' : 'var(--status-error)',
          }}
        >
          <span>
            {remainingAbsMinor === 0
              ? 'Exact penny balance matched ($0.00 remaining)'
              : 'Split amounts must equal original total'}
          </span>
          <span>
            Remaining:{' '}
            <SensitiveValue
              kind="money"
              amountMinor={remainingAbsMinor * sign}
              currency={tx.currency}
            />
          </span>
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

        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="space-y-2.5">
            {rows.map((row, idx) => (
              <div
                key={row.key}
                className="rounded-xl border p-3 grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="sm:col-span-4">
                  <CurrencyInput
                    compact
                    label={`Split ${idx + 1} Amount`}
                    currency={tx.currency}
                    value={row.amountInput}
                    data-testid={`split-amount-input-${idx}`}
                    onValueChange={(val) =>
                      setRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, amountInput: val } : r)),
                      )
                    }
                  />
                </div>
                <div className="sm:col-span-4">
                  <label className="block text-[11px] font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                    Category
                  </label>
                  <select
                    aria-label={`Split ${idx + 1} Category`}
                    data-testid={`split-category-select-${idx}`}
                    value={row.categoryId}
                    onChange={(e) =>
                      setRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, categoryId: e.target.value } : r)),
                      )
                    }
                    className="w-full h-8 rounded-lg border px-2 text-xs"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <option value="">Uncategorized</option>
                    {categories.map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="sm:col-span-3">
                  <label className="block text-[11px] font-medium mb-1" style={{ color: 'var(--text-secondary)' }}>
                    Note
                  </label>
                  <input
                    type="text"
                    aria-label={`Split ${idx + 1} Note`}
                    placeholder="Optional note"
                    value={row.notes}
                    onChange={(e) =>
                      setRows((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, notes: e.target.value } : r)),
                      )
                    }
                    className="w-full h-8 rounded-lg border px-2.5 text-xs"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  />
                </div>
                <div className="sm:col-span-1 flex justify-end">
                  <button
                    type="button"
                    disabled={rows.length <= 2}
                    aria-label={`Remove split row ${idx + 1}`}
                    onClick={() => setRows((prev) => prev.filter((_, i) => i !== idx))}
                    className="p-1.5 rounded cursor-pointer disabled:opacity-30"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <button
            type="button"
            data-testid="add-split-row-btn"
            onClick={() =>
              setRows((prev) => [
                ...prev,
                {
                  key: `row-${Date.now()}-${prev.length + 1}`,
                  amountInput: remainingAbsMinor > 0 ? formatMinorToInputString(remainingAbsMinor, tx.currency) : '0',
                  categoryId: '',
                  notes: '',
                },
              ])
            }
            className="inline-flex items-center gap-1.5 text-xs font-medium cursor-pointer"
            style={{ color: 'var(--brand-primary)' }}
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Split Row</span>
          </button>

          <div className="flex justify-end gap-2 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <Button type="button" variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              data-testid="confirm-split-btn"
              disabled={!canSubmit}
              loading={splitMutation.isPending}
            >
              Confirm Split
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
