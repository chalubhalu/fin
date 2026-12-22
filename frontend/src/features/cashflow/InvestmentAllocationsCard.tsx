import type { Dispatch, SetStateAction } from 'react';
import { FileText, Plus, RotateCcw, Trash2 } from 'lucide-react';
import type {
  AccountDTO,
  CashflowActualsSuggestionResponse,
  CashflowInvestmentAllocation,
  YtdModelSuggestionsResponse,
} from '../../types/api';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { TextInput } from '../../components/ui/TextInput';
import { generateClientId } from '../../lib/id';
import { formatMinorToInputString } from '../../lib/money';

export interface AllocationRow {
  id: string;
  label: string;
  target_account_id: string;
  monthlyStr: string;
  source: CashflowInvestmentAllocation['source'];
  source_document_id: string | null;
  source_document_title: string | null;
  is_overridden: boolean;
}

function minorToStr(minor: number): string {
  return minor ? formatCurrencyInputDisplay(formatMinorToInputString(minor)) : '';
}

export function InvestmentAllocationsCard({
  allocations,
  setAllocations,
  accounts,
  allocatedInvestmentsMinor,
  employeeFundedAllocatedMinor,
  projectedSavingsMinor,
  allocPct,
  mult,
  unitSuffix,
  inferredFlows,
  ytdContributionItems,
  onOpenDocument,
}: {
  allocations: AllocationRow[];
  setAllocations: Dispatch<SetStateAction<AllocationRow[]>>;
  accounts: AccountDTO[];
  allocatedInvestmentsMinor: number;
  employeeFundedAllocatedMinor: number;
  projectedSavingsMinor: number;
  allocPct: number;
  mult: number;
  unitSuffix: string;
  inferredFlows: CashflowActualsSuggestionResponse['inferred_investment_flows'] | undefined;
  ytdContributionItems: YtdModelSuggestionsResponse['contribution_items'] | undefined;
  onOpenDocument: (docId: string) => void;
}) {
  return (
    <section
      data-testid="investment-allocations-card"
      className="rounded-[14px] border p-5 space-y-4"
      style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">
            5. Account-Linked Investment Allocations (
            <SensitiveValue
              kind="money"
              amountMinor={allocatedInvestmentsMinor * mult}
              showCents={false}
            />
            {unitSuffix})
          </h3>
          <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
            Route monthly surplus &amp; payroll contributions directly to specific accounts (feeds
            Forecast)
          </p>
        </div>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          data-testid="add-investment-alloc-btn"
          onClick={() =>
            setAllocations((prev) => [
              ...prev,
              {
                id: generateClientId(),
                label: 'Monthly Investing',
                target_account_id: accounts[0]?.id ?? '',
                monthlyStr: '',
                source: 'post_tax_surplus',
                source_document_id: null,
                source_document_title: null,
                is_overridden: false,
              },
            ])
          }
        >
          <Plus className="h-3.5 w-3.5" />
          <span>Add Allocation</span>
        </Button>
      </div>

      {/* Allocated vs Surplus bar */}
      <div className="space-y-1.5 text-xs">
        <div className="flex justify-between">
          <span style={{ color: 'var(--text-secondary)' }}>
            Employee-Funded Allocated:{' '}
            <strong>
              <SensitiveValue
                kind="money"
                amountMinor={employeeFundedAllocatedMinor * mult}
                showCents={false}
              />
            </strong>{' '}
            /{' '}
            <SensitiveValue
              kind="money"
              amountMinor={Math.max(0, projectedSavingsMinor) * mult}
              showCents={false}
            />
          </span>
          <span className="tabular-nums font-semibold">{allocPct}%</span>
        </div>
        <div
          className="h-2 w-full rounded-full overflow-hidden"
          style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
        >
          <div
            className="h-full rounded-full"
            style={{ width: `${allocPct}%`, backgroundColor: 'var(--brand-primary)' }}
          />
        </div>
      </div>

      {(inferredFlows?.length ?? 0) > 0 && (
        <div
          data-testid="inferred-investment-flows-strip"
          className="rounded-xl border px-3 py-2.5 space-y-2"
          style={{
            borderColor: 'var(--border-subtle)',
            backgroundColor: 'var(--bg-surface-subtle)',
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
              Inferred Monthly Investment Inflows
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="apply-inferred-flows-btn"
              onClick={() => {
                const flows = inferredFlows ?? [];
                if (flows.length === 0) return;
                setAllocations((prev) => {
                  const next = [...prev];
                  for (const f of flows) {
                    const existingIdx = next.findIndex(
                      (r) => r.target_account_id === f.target_account_id && r.source === f.source,
                    );
                    const updatedRow: AllocationRow = {
                      id: existingIdx >= 0 ? next[existingIdx]!.id : generateClientId(),
                      label: f.account_name,
                      target_account_id: f.target_account_id,
                      monthlyStr: minorToStr(f.monthly_amount_minor),
                      source: f.source,
                      source_document_id: null,
                      source_document_title: null,
                      is_overridden: false,
                    };
                    if (existingIdx >= 0) {
                      next[existingIdx] = updatedRow;
                    } else {
                      next.push(updatedRow);
                    }
                  }
                  return next;
                });
              }}
            >
              Apply Inferred Flows
            </Button>
          </div>
          <div className="flex flex-wrap gap-2">
            {inferredFlows!.map((flow) => (
              <div
                key={`${flow.target_account_id}-${flow.source}`}
                className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px]"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--text-secondary)',
                }}
              >
                <span className="font-medium" style={{ color: 'var(--text-primary)' }}>
                  {flow.account_name}
                </span>
                <span
                  className="tabular-nums font-semibold"
                  style={{ color: 'var(--brand-primary)' }}
                >
                  <SensitiveValue kind="money" amountMinor={flow.monthly_amount_minor} showCents={false} />/mo
                </span>
                <span style={{ color: 'var(--text-muted)' }}>· {flow.basis_label}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {allocations.length > 0 && (
        <div className="space-y-2">
          {allocations.map((row, idx) => (
            <div key={row.id} className="space-y-1">
              <div className="grid grid-cols-12 gap-2 items-center">
                <div className="col-span-3">
                  <TextInput
                    compact
                    placeholder="Label"
                    value={row.label}
                    onChange={(e) =>
                      setAllocations((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, label: e.target.value } : r)),
                      )
                    }
                  />
                </div>
                <div className="col-span-3">
                  <Select
                    compact
                    value={row.target_account_id}
                    onChange={(e) =>
                      setAllocations((prev) =>
                        prev.map((r, i) =>
                          i === idx ? { ...r, target_account_id: e.target.value } : r,
                        ),
                      )
                    }
                  >
                    <option value="">Unlinked / Cash</option>
                    {accounts.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="col-span-3">
                  <Select
                    compact
                    value={row.source}
                    onChange={(e) =>
                      setAllocations((prev) =>
                        prev.map((r, i) =>
                          i === idx
                            ? { ...r, source: e.target.value as AllocationRow['source'] }
                            : r,
                        ),
                      )
                    }
                  >
                    <option value="post_tax_surplus">Post-Tax Surplus</option>
                    <option value="payroll_pretax">401(k) Pre-Tax</option>
                    <option value="payroll_aftertax">Mega Backdoor</option>
                    <option value="employer_match">Employer Match</option>
                    <option value="payroll_rsu">RSU / Equity Vest</option>
                  </Select>
                </div>
                <div className="col-span-2">
                  <CurrencyInput
                    compact
                    placeholder="$/mo"
                    value={row.monthlyStr}
                    onValueChange={(val) =>
                      setAllocations((prev) =>
                        prev.map((r, i) =>
                          i === idx
                            ? {
                                ...r,
                                monthlyStr: val,
                                is_overridden: Boolean(r.source_document_id) || r.is_overridden,
                              }
                            : r,
                        ),
                      )
                    }
                  />
                </div>
                <div className="col-span-1 flex justify-end">
                  <button
                    type="button"
                    aria-label={`Remove ${row.label}`}
                    onClick={() => setAllocations((prev) => prev.filter((_, i) => i !== idx))}
                    className="p-1.5 cursor-pointer"
                    style={{ color: 'var(--status-error)' }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              {(row.source_document_id || row.is_overridden) && (
                <div className="flex flex-wrap items-center gap-2 text-[11px] px-1">
                  {row.source_document_id && (
                    <button
                      type="button"
                      onClick={() => onOpenDocument(row.source_document_id!)}
                      className="inline-flex items-center gap-1 hover:underline cursor-pointer"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      <FileText className="h-3 w-3" />
                      <span>{row.source_document_title ?? 'Source Document'}</span>
                    </button>
                  )}
                  {row.is_overridden && (
                    <>
                      <span
                        className="rounded px-1.5 py-0.5 text-[10px] font-semibold"
                        style={{ backgroundColor: 'rgba(217, 119, 6, 0.14)', color: '#B45309' }}
                      >
                        Overridden
                      </span>
                      {(() => {
                        const match = ytdContributionItems?.find(
                          (item) =>
                            item.source === row.source &&
                            item.label.trim().toLowerCase() === row.label.trim().toLowerCase(),
                        );
                        if (!match) return null;
                        return (
                          <button
                            type="button"
                            onClick={() =>
                              setAllocations((prev) =>
                                prev.map((r, i) =>
                                  i === idx
                                    ? {
                                        ...r,
                                        monthlyStr: minorToStr(match.monthly_amount_minor),
                                        is_overridden: false,
                                      }
                                    : r,
                                ),
                              )
                            }
                            className="inline-flex items-center gap-0.5 hover:underline cursor-pointer"
                            style={{ color: 'var(--text-secondary)' }}
                          >
                            <RotateCcw className="h-2.5 w-2.5" />
                            <span>Reset</span>
                          </button>
                        );
                      })()}
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
