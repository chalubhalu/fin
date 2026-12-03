import { Tag } from 'lucide-react';
import type { CategoryDTO } from '../../types/api';

interface TransactionsBulkBarProps {
  selectedIds: string[];
  categories: CategoryDTO[];
  bulkCategoryId: string;
  onBulkCategoryChange: (id: string) => void;
  bulkTagInput: string;
  onBulkTagChange: (val: string) => void;
  isPending: boolean;
  onClearSelection: () => void;
  onApplyCategory: (categoryId: string) => void;
  onAddTag: (tag: string) => void;
  onMarkReviewed: () => void;
  onExcludeFromCashflow: () => void;
}

export function TransactionsBulkBar({
  selectedIds,
  categories,
  bulkCategoryId,
  onBulkCategoryChange,
  bulkTagInput,
  onBulkTagChange,
  isPending,
  onClearSelection,
  onApplyCategory,
  onAddTag,
  onMarkReviewed,
  onExcludeFromCashflow,
}: TransactionsBulkBarProps) {
  if (selectedIds.length === 0) return null;

  return (
    <div
      data-testid="tx-bulk-bar"
      className="sticky top-2 z-20 rounded-xl border px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs shadow-sm"
      style={{
        borderColor: 'var(--brand-primary)',
        backgroundColor: 'var(--bg-surface)',
      }}
    >
      <div className="flex items-center gap-2">
        <span className="font-semibold" style={{ color: 'var(--brand-primary)' }}>
          {selectedIds.length} selected
        </span>
        <button
          type="button"
          onClick={onClearSelection}
          className="underline cursor-pointer"
          style={{ color: 'var(--text-secondary)' }}
        >
          Clear
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Bulk category"
          data-testid="bulk-category-select"
          value={bulkCategoryId}
          onChange={(e) => onBulkCategoryChange(e.target.value)}
          className="rounded-lg border px-2 py-1 text-xs"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
        >
          <option value="">Set Category…</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <button
          type="button"
          data-testid="bulk-apply-category-btn"
          disabled={!bulkCategoryId || isPending}
          onClick={() => onApplyCategory(bulkCategoryId)}
          className="rounded-lg px-2.5 py-1 font-medium text-white cursor-pointer disabled:opacity-50"
          style={{ backgroundColor: 'var(--brand-primary)' }}
        >
          Apply Category
        </button>
        <div className="inline-flex items-center gap-1">
          <input
            type="text"
            data-testid="bulk-tag-input"
            placeholder="Tag name…"
            value={bulkTagInput}
            onChange={(e) => onBulkTagChange(e.target.value)}
            className="w-28 rounded-lg border px-2 py-1 text-xs"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          />
          <button
            type="button"
            data-testid="bulk-add-tag-btn"
            disabled={!bulkTagInput.trim() || isPending}
            onClick={() => onAddTag(bulkTagInput.trim())}
            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 font-medium cursor-pointer disabled:opacity-50"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-primary)' }}
          >
            <Tag className="h-3 w-3" />
            <span>Add Tag</span>
          </button>
        </div>
        <button
          type="button"
          data-testid="bulk-review-btn"
          disabled={isPending}
          onClick={onMarkReviewed}
          className="rounded-lg border px-2.5 py-1 font-medium cursor-pointer"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--fin-gain)' }}
        >
          Mark Reviewed
        </button>
        <button
          type="button"
          data-testid="bulk-exclude-btn"
          disabled={isPending}
          onClick={onExcludeFromCashflow}
          className="rounded-lg border px-2.5 py-1 font-medium cursor-pointer"
          style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-secondary)' }}
        >
          Exclude from Cashflow
        </button>
      </div>
    </div>
  );
}
