import { useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { parseAmountToMinor } from '../../lib/money';
import type { AccountDTO, HoldingDTO } from '../../types/api';

export function HoldingDetailDrawer({
  symbol,
  holdings,
  onClose,
}: {
  symbol: string;
  holdings: HoldingDTO[];
  onClose: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/40"
      role="dialog"
      aria-modal="true"
      aria-label={`Holding details for ${symbol}`}
    >
      <div
        className="w-full max-w-md h-full overflow-y-auto border-l p-6 space-y-5"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-start justify-between">
          <div>
            <div className="font-mono-ticker text-lg font-semibold">{symbol}</div>
            <div className="text-xs" style={{ color: 'var(--text-secondary)' }}>
              {holdings[0]?.name}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
            Positions by Account
          </div>
          {holdings.map((pos) => (
            <div
              key={pos.id}
              className="rounded-xl border p-4 space-y-2 text-xs"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div className="flex items-center justify-between font-medium text-sm">
                <span>{pos.account_name}</span>
                <SensitiveValue kind="money" amountMinor={pos.market_value_minor} />
              </div>
              <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                <span>Quantity</span>
                <SensitiveValue kind="quantity" quantityDecimal={pos.quantity_decimal} />
              </div>
              <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                <span>Unit Price ({pos.quote_source ?? 'manual'})</span>
                <span className="tabular-nums">${pos.unit_price_decimal}</span>
              </div>
              <div className="flex justify-between" style={{ color: 'var(--text-secondary)' }}>
                <span>Cost Basis ({pos.cost_basis_method})</span>
                {pos.cost_basis_minor !== null ? (
                  <SensitiveValue kind="money" amountMinor={pos.cost_basis_minor} />
                ) : (
                  <span>—</span>
                )}
              </div>
              <div className="flex justify-between font-medium">
                <span style={{ color: 'var(--text-secondary)' }}>Unrealized Gain/Loss</span>
                {pos.unrealized_gain_minor !== null ? (
                  <span
                    style={{
                      color: pos.unrealized_gain_minor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)',
                    }}
                  >
                    <SensitiveValue kind="money" amountMinor={pos.unrealized_gain_minor} signed />
                  </span>
                ) : (
                  <span>—</span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PortfolioStatementModal({
  accounts,
  onClose,
  onIngest,
}: {
  accounts: AccountDTO[];
  onClose: () => void;
  onIngest: (payload: {
    file: File | null;
    accountId: string;
    periodStart: string;
    periodEnd: string;
    beginningValueMinor?: number | undefined;
    endingValueMinor?: number | undefined;
    netContributionsMinor?: number | undefined;
    dividendsMinor?: number | undefined;
  }) => Promise<void>;
}) {
  const [acctId, setAcctId] = useState('');
  const [start, setStart] = useState('2026-01-01');
  const [end, setEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [beg, setBeg] = useState('');
  const [endVal, setEndVal] = useState('');
  const [contrib, setContrib] = useState('');
  const [div, setDiv] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const chosenId = acctId || accounts[0]?.id;
    if (!chosenId) {
      setError('Select an investment account first.');
      return;
    }
    const toMinor = (v: string) => parseAmountToMinor(v.trim() === '' ? '0' : v, 'USD') ?? 0;
    try {
      await onIngest({
        file,
        accountId: chosenId,
        periodStart: start,
        periodEnd: end,
        beginningValueMinor: beg.trim() ? toMinor(beg) : undefined,
        endingValueMinor: endVal.trim() ? toMinor(endVal) : undefined,
        netContributionsMinor: contrib.trim() ? toMinor(contrib) : undefined,
        dividendsMinor: div.trim() ? toMinor(div) : undefined,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to ingest statement.');
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Ingest Portfolio Statement"
    >
      <div
        className="w-full max-w-md rounded-[14px] border p-6 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold">Ingest Portfolio Statement</h2>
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
        {error && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {error}
          </div>
        )}
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 text-xs">
          <select
            value={acctId || accounts[0]?.id || ''}
            onChange={(e) => setAcctId(e.target.value)}
            className="w-full rounded-lg border px-3 py-2 text-sm text-slate-900 dark:text-slate-100"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
          >
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <div className="grid grid-cols-2 gap-2">
            <DatePicker
              value={start}
              onChange={setStart}
              ariaLabel="Statement Start Date"
              placeholder="Start date"
              allowClear
              className="w-full"
            />
            <DatePicker
              value={end}
              onChange={setEnd}
              ariaLabel="Statement End Date"
              placeholder="End date"
              allowClear
              className="w-full"
            />
          </div>
          <FileDropzone
            accept=".pdf,.csv,.xlsx"
            selectedFile={file}
            testId="portfolio-doc-dropzone"
            label="Drag & drop Brokerage / 401(k) / HSA / 529 statement (.pdf, .csv, or .xlsx)"
            hint="Max 10 MB"
            onFileSelect={setFile}
          />
          <div className="grid grid-cols-2 gap-2">
            <CurrencyInput compact placeholder="Beginning Value" value={beg} onValueChange={setBeg} />
            <CurrencyInput compact placeholder="Ending Value" value={endVal} onValueChange={setEndVal} />
            <CurrencyInput compact placeholder="Net Contributions" value={contrib} onValueChange={setContrib} />
            <CurrencyInput compact placeholder="Dividends" value={div} onValueChange={setDiv} />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm">
              Save Statement
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
