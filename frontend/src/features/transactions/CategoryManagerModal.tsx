import { useState, type FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Check, Pencil, Plus, Trash2, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { CategoryDTOSchema, type CategoryDTO } from '../../types/api';
import { Button } from '../../components/ui/Button';

const PRESET_COLORS = ['#10B981', '#3B82F6', '#F59E0B', '#EF4444', '#8B5CF6', '#64748B'];

export function CategoryManagerModal({
  categories,
  onClose,
  onChanged,
}: {
  categories: CategoryDTO[];
  onClose: () => void;
  onChanged: () => void;
}) {
  const [name, setName] = useState('');
  const [groupType, setGroupType] = useState<'income' | 'expense' | 'transfer'>('expense');
  const [color, setColor] = useState(PRESET_COLORS[0]!);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState('');
  const [error, setError] = useState<string | null>(null);

  const createCategory = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/categories', {
        method: 'POST',
        body: { name: name.trim(), group_type: groupType, color },
        schema: CategoryDTOSchema,
      }),
    onSuccess: () => {
      setName('');
      setError(null);
      onChanged();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to create category.'),
  });

  const patchCategory = useMutation({
    mutationFn: ({ id, nextName }: { id: string; nextName: string }) =>
      apiRequest(`/api/v1/categories/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: { name: nextName.trim() },
      }),
    onSuccess: () => {
      setEditingId(null);
      setEditingName('');
      setError(null);
      onChanged();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to update category.'),
  });

  const deleteCategory = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/categories/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    onSuccess: () => {
      setError(null);
      onChanged();
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : 'Failed to delete category.'),
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    createCategory.mutate();
  };

  return (
    <div
      data-testid="manage-categories-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Manage Categories"
    >
      <div
        className="w-full max-w-lg max-h-[85vh] overflow-y-auto rounded-[14px] border p-5 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold">Manage Categories</h2>
            <p className="text-xs" style={{ color: 'var(--text-muted)' }}>
              Add, rename, or remove categories cleanly (deleted categories move transactions to Uncategorized).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close categories modal"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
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

        <form
          onSubmit={handleCreate}
          className="rounded-xl border p-3 space-y-2.5"
          style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div className="text-xs font-semibold">New Category</div>
          <div className="flex flex-wrap gap-2 items-center">
            <input
              type="text"
              required
              data-testid="new-category-name-input"
              placeholder="Category name (e.g. Pets)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="flex-1 min-w-[160px] rounded-lg border px-2.5 py-1.5 text-xs"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            />
            <select
              data-testid="new-category-group-select"
              aria-label="Category group"
              value={groupType}
              onChange={(e) => setGroupType(e.target.value as 'income' | 'expense' | 'transfer')}
              className="rounded-lg border px-2.5 py-1.5 text-xs"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-surface)',
              }}
            >
              <option value="expense">Expense</option>
              <option value="income">Income</option>
              <option value="transfer">Transfer</option>
            </select>
            <div className="flex items-center gap-1">
              {PRESET_COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-label={`Color ${c}`}
                  onClick={() => setColor(c)}
                  className="h-5 w-5 rounded-full cursor-pointer"
                  style={{
                    backgroundColor: c,
                    outline: color === c ? '2px solid var(--brand-primary)' : 'none',
                    outlineOffset: '1px',
                  }}
                />
              ))}
            </div>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              data-testid="create-category-btn"
              loading={createCategory.isPending}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add</span>
            </Button>
          </div>
        </form>

        <div className="divide-y rounded-xl border" style={{ borderColor: 'var(--border-subtle)' }}>
          {categories.map((cat) => (
            <div key={cat.id} className="px-3 py-2 flex items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 min-w-0 flex-1">
                <span
                  className="h-2.5 w-2.5 rounded-full shrink-0"
                  style={{ backgroundColor: cat.color ?? '#64748B' }}
                />
                {editingId === cat.id ? (
                  <input
                    type="text"
                    data-testid={`edit-category-input-${cat.id}`}
                    value={editingName}
                    onChange={(e) => setEditingName(e.target.value)}
                    className="flex-1 rounded border px-2 py-1 text-xs"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  />
                ) : (
                  <span className="font-medium truncate">{cat.name}</span>
                )}
                <span
                  className="rounded-full px-2 py-0.5 text-[10px] capitalize shrink-0"
                  style={{
                    backgroundColor: 'var(--bg-surface-subtle)',
                    color: 'var(--text-secondary)',
                  }}
                >
                  {cat.group_type}
                </span>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                {editingId === cat.id ? (
                  <>
                    <button
                      type="button"
                      data-testid={`save-category-btn-${cat.id}`}
                      aria-label={`Save ${cat.name}`}
                      onClick={() => {
                        if (editingName.trim()) {
                          patchCategory.mutate({ id: cat.id, nextName: editingName });
                        }
                      }}
                      className="p-1 rounded cursor-pointer"
                      style={{ color: 'var(--fin-gain)' }}
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label="Cancel rename"
                      onClick={() => setEditingId(null)}
                      className="p-1 rounded cursor-pointer"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    data-testid={`edit-category-btn-${cat.id}`}
                    aria-label={`Rename ${cat.name}`}
                    onClick={() => {
                      setEditingId(cat.id);
                      setEditingName(cat.name);
                    }}
                    className="p-1 rounded cursor-pointer"
                    style={{ color: 'var(--text-secondary)' }}
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  type="button"
                  data-testid={`delete-category-btn-${cat.id}`}
                  aria-label={`Delete ${cat.name}`}
                  disabled={deleteCategory.isPending}
                  onClick={() => deleteCategory.mutate(cat.id)}
                  className="p-1 rounded cursor-pointer"
                  style={{ color: 'var(--status-error)' }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
