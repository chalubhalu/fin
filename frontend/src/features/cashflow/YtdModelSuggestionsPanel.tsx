import { FileText } from 'lucide-react';
import type { YtdModelSuggestionsResponse } from '../../types/api';
import { Button } from '../../components/ui/Button';
import { SensitiveValue } from '../../components/ui/SensitiveValue';

export function YtdModelSuggestionsPanel({
  ytd,
  onOpenDocument,
  onApplyModeledValues,
}: {
  ytd: YtdModelSuggestionsResponse | undefined;
  onOpenDocument: (docId: string) => void;
  onApplyModeledValues: () => void;
}) {
  if (!ytd || (!ytd.income_items.length && !ytd.contribution_items.length)) {
    return null;
  }

  return (
    <section
      data-testid="ytd-model-suggestions-card"
      className="rounded-[14px] border p-4 space-y-3"
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderColor: 'var(--border-subtle)',
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">Modeled from Uploaded YTD Summary</h3>
          <div className="flex flex-wrap items-center gap-1.5 mt-1">
            {(ytd.sources ?? []).map((src) => (
              <button
                key={src.document_id}
                type="button"
                data-testid={`ytd-source-citation-${src.document_id}`}
                onClick={() => onOpenDocument(src.document_id)}
                className="inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium hover:underline cursor-pointer"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                  color: 'var(--brand-primary)',
                }}
              >
                <FileText className="h-3 w-3" />
                <span>{src.title}</span>
              </button>
            ))}
          </div>
        </div>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          data-testid="apply-ytd-model-btn"
          onClick={onApplyModeledValues}
        >
          Apply Modeled Values
        </Button>
      </div>

      <div className="flex flex-wrap gap-2 text-xs">
        {(ytd.income_items ?? []).map((item) => (
          <div
            key={`ytd-inc-${item.name}`}
            className="rounded-lg border px-2.5 py-1.5 flex items-center gap-2"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <span className="font-medium">{item.name}</span>
            <span className="font-semibold tabular-nums" style={{ color: 'var(--fin-gain)' }}>
              <SensitiveValue
                kind="money"
                amountMinor={item.monthly_amount_minor}
                showCents={false}
              />
              /mo
            </span>
            {item.basis_label && (
              <span style={{ color: 'var(--text-muted)' }}>({item.basis_label})</span>
            )}
          </div>
        ))}
        {(ytd.contribution_items ?? []).map((item) => {
          const targetAcctName = item.target_account_name ?? item.account_name;
          return (
            <div
              key={`ytd-contrib-${item.source}-${item.label}`}
              className="rounded-lg border px-2.5 py-1.5 flex items-center gap-2"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
              }}
            >
              <span className="font-medium">{item.label}</span>
              <span
                className="font-semibold tabular-nums"
                style={{ color: 'var(--brand-primary)' }}
              >
                <SensitiveValue
                  kind="money"
                  amountMinor={item.monthly_amount_minor}
                  showCents={false}
                />
                /mo
              </span>
              {targetAcctName && (
                <span
                  className="text-[11px] font-medium"
                  style={{ color: 'var(--text-secondary)' }}
                >
                  → {targetAcctName}
                </span>
              )}
              {item.basis_label && (
                <span style={{ color: 'var(--text-muted)' }}>({item.basis_label})</span>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
