import { useState, type FormEvent } from 'react';
import { History, X } from 'lucide-react';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { DatePicker } from '../../components/ui/DatePicker';
import { Select } from '../../components/ui/Select';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { TextInput } from '../../components/ui/TextInput';
import { formatMinorToInputString, parseAmountToMinor } from '../../lib/money';
import type { AccountDTO, AccountSnapshotsResponse } from '../../types/api';

const CURRENCIES = ['USD', 'CAD', 'EUR', 'GBP', 'INR', 'JPY', 'CHF', 'AUD'] as const;

export function EditAccountModal({
  account,
  isPending,
  serverError,
  onClose,
  onSave,
}: {
  account: AccountDTO;
  isPending: boolean;
  serverError: string | null;
  onClose: () => void;
  onSave: (body: Record<string, unknown>) => void;
}) {
  const [name, setName] = useState(account.name);
  const [instId, setInstId] = useState(account.institution_id ?? 'custom');
  const [customInst, setCustomInst] = useState(account.custom_institution_name ?? '');
  const [accountClass, setAccountClass] = useState(account.account_class);
  const [currency, setCurrency] = useState(account.currency);
  const [balanceInput, setBalanceInput] = useState(() =>
    formatCurrencyInputDisplay(
      formatMinorToInputString(account.current_balance_minor, account.currency),
      account.currency,
    ),
  );
  const [visibility, setVisibility] = useState<'household' | 'private'>(account.visibility);
  const [ownership, setOwnership] = useState<'individual' | 'shared'>(account.ownership_scope);
  const [proxySymbol, setProxySymbol] = useState(account.proxy_symbol ?? 'VOO');
  const [localError, setLocalError] = useState<string | null>(null);

  const errorMsg = localError ?? serverError;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    const raw = balanceInput.trim() === '' ? '0' : balanceInput;
    const minor = parseAmountToMinor(raw, currency);
    if (minor === null) {
      setLocalError('Enter a valid numeric balance.');
      return;
    }
    if (instId === 'custom' && !customInst.trim()) {
      setLocalError('Enter the custom institution name.');
      return;
    }

    onSave({
      name: name.trim(),
      institution_id: instId,
      ...(instId === 'custom'
        ? { custom_institution_name: customInst.trim() }
        : { custom_institution_name: null }),
      account_class: accountClass,
      ...(accountClass === 'investment' || accountClass === 'retirement'
        ? { proxy_symbol: proxySymbol }
        : {}),
      is_liability: accountClass === 'credit' || accountClass === 'loan',
      currency,
      current_balance_minor: minor,
      visibility: ownership === 'shared' ? 'household' : visibility,
      ownership_scope: ownership,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Edit Account"
    >
      <div
        className="w-full max-w-lg rounded-[14px] border p-6 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold">Edit Account</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="rounded-lg px-3 py-2 text-xs font-medium"
            style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
          >
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          <TextInput
            label="Account Name"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
          />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Select label="Institution" value={instId} onChange={(e) => setInstId(e.target.value)}>
              <option value="chase">Chase</option>
              <option value="stanford_fcu">Stanford FCU</option>
              <option value="robinhood_banking">Robinhood Banking</option>
              <option value="robinhood_brokerage">Robinhood Brokerage</option>
              <option value="schwab">Charles Schwab</option>
              <option value="vanguard">Vanguard</option>
              <option value="my529">my529</option>
              <option value="healthequity">HealthEquity</option>
              <option value="custom">Other / Custom</option>
            </Select>

            <Select
              label="Account Class"
              value={accountClass}
              onChange={(e) => setAccountClass(e.target.value)}
            >
              <option value="depository">Cash &amp; Banking</option>
              <option value="credit">Credit Card</option>
              <option value="investment">Taxable Brokerage</option>
              <option value="retirement">Retirement (IRA / 401k)</option>
              <option value="hsa">HSA</option>
              <option value="529">529 Education</option>
              <option value="crypto">Crypto</option>
              <option value="loan">Loan / Liability</option>
              <option value="real_asset">Real Asset</option>
            </Select>
          </div>

          {instId === 'custom' && (
            <TextInput
              label="Custom Institution Name"
              required
              value={customInst}
              onChange={(e) => setCustomInst(e.target.value)}
            />
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Select label="Currency" value={currency} onChange={(e) => setCurrency(e.target.value)}>
              {CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
            <div className="sm:col-span-2">
              <CurrencyInput
                label={`Current Balance (${currency})`}
                currency={currency}
                placeholder="0"
                value={balanceInput}
                onValueChange={setBalanceInput}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 pt-1">
            <Select
              label="Ownership"
              value={ownership}
              onChange={(e) => setOwnership(e.target.value as 'individual' | 'shared')}
            >
              <option value="individual">Individual</option>
              <option value="shared">Joint (Shared)</option>
            </Select>
            <Select
              label="Visibility"
              value={ownership === 'shared' ? 'household' : visibility}
              disabled={ownership === 'shared'}
              onChange={(e) => setVisibility(e.target.value as 'household' | 'private')}
            >
              <option value="household">Household</option>
              <option value="private">Private</option>
            </Select>
          </div>

          {(accountClass === 'investment' || accountClass === 'retirement') && (
            <Select
              label="Fallback Benchmark Proxy (when holdings are unsynced)"
              value={proxySymbol}
              onChange={(e) => setProxySymbol(e.target.value)}
              data-testid="account-proxy-select"
            >
              <option value="VOO">VOO (S&amp;P 500 — Default)</option>
              <option value="VTI">VTI (US Total Market)</option>
              <option value="VXUS">VXUS (Intl Equity)</option>
              <option value="BND">BND (US Bonds)</option>
              <option value="CONSTANT">CONSTANT (Hold Flat)</option>
            </Select>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              loading={isPending}
              data-testid="save-account-edit-btn"
            >
              Save Changes
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function DeleteAccountModal({
  account,
  isPending,
  onClose,
  onConfirm,
}: {
  account: AccountDTO;
  isPending: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Confirm Delete Account"
    >
      <div
        className="w-full max-w-sm rounded-[14px] border p-6 space-y-4"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <h2 className="text-base font-semibold">Delete Account?</h2>
        <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
          Permanently remove <strong>{account.name}</strong> and its balance history and transactions
          from your local vault?
        </p>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            Cancel
          </button>
          <button
            type="button"
            data-testid="confirm-delete-account-btn"
            disabled={isPending}
            onClick={onConfirm}
            className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white cursor-pointer"
            style={{ backgroundColor: 'var(--status-error)' }}
          >
            {isPending ? 'Deleting…' : 'Delete Account'}
          </button>
        </div>
      </div>
    </div>
  );
}

export function AccountHistoryModal({
  account,
  snapshotsData,
  isLoading,
  isPending,
  serverError,
  onClose,
  onSubmitSnapshot,
}: {
  account: AccountDTO;
  snapshotsData?: AccountSnapshotsResponse | undefined;
  isLoading: boolean;
  isPending: boolean;
  serverError: string | null;
  onClose: () => void;
  onSubmitSnapshot: (body: { snapshot_date: string; balance_minor: number }) => void;
}) {
  const [snapDateInput, setSnapDateInput] = useState(() => new Date().toISOString().slice(0, 10));
  const [snapBalInput, setSnapBalInput] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  const errorMsg = localError ?? serverError;
  const snaps = snapshotsData?.snapshots ?? [];
  const first = snaps[0];
  const last = snaps[snaps.length - 1];
  const growthPct =
    first && last && snaps.length >= 2 && first.balance_minor !== 0
      ? ((last.balance_minor - first.balance_minor) / Math.abs(first.balance_minor)) * 100
      : null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Account Historical States"
      data-testid="account-history-modal"
    >
      <div
        className="w-full max-w-lg max-h-[85vh] flex flex-col rounded-[14px] border overflow-hidden"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div
          className="px-5 py-3.5 border-b flex items-center justify-between gap-3"
          style={{ borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center gap-2 min-w-0">
            <History className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
            <div className="min-w-0">
              <h3 className="text-sm font-semibold truncate">{account.name} — Historical States</h3>
              <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                Chronological balance snapshots &amp; statements
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close history modal"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {errorMsg && (
            <div
              role="alert"
              className="rounded-lg px-3 py-2 text-xs font-medium"
              style={{ backgroundColor: 'var(--status-error-bg)', color: 'var(--status-error)' }}
            >
              {errorMsg}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              setLocalError(null);
              const balMinor = parseAmountToMinor(snapBalInput.trim() || '0', account.currency);
              if (balMinor === null) {
                setLocalError('Enter a valid numeric balance.');
                return;
              }
              onSubmitSnapshot({ snapshot_date: snapDateInput, balance_minor: balMinor });
              setSnapBalInput('');
            }}
            className="rounded-xl border p-3 space-y-2.5"
            style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
          >
            <div className="text-xs font-semibold">Add Historical Balance Point</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div>
                <label className="block text-[11px] font-medium mb-1" htmlFor="acct-snap-date">
                  Date
                </label>
                <DatePicker
                  id="acct-snap-date"
                  value={snapDateInput}
                  onChange={setSnapDateInput}
                  ariaLabel="Snapshot Date"
                  required
                  className="w-full"
                />
              </div>
              <CurrencyInput
                compact
                label="Balance"
                currency={account.currency}
                placeholder="0"
                value={snapBalInput}
                onValueChange={setSnapBalInput}
              />
            </div>
            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm" loading={isPending}>
                Save Historical State
              </Button>
            </div>
          </form>

          {isLoading ? (
            <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
              Loading account history…
            </div>
          ) : snaps.length === 0 ? (
            <div className="text-xs py-6 text-center" style={{ color: 'var(--text-muted)' }}>
              No historical snapshots recorded for this account yet.
            </div>
          ) : (
            <div className="space-y-2">
              {growthPct !== null && (
                <div className="text-xs flex items-center justify-between px-1">
                  <span style={{ color: 'var(--text-secondary)' }}>
                    Period Growth ({first!.snapshot_date} → {last!.snapshot_date})
                  </span>
                  <span
                    className="font-semibold tabular-nums"
                    style={{ color: growthPct >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)' }}
                  >
                    {growthPct >= 0 ? '+' : ''}
                    {growthPct.toFixed(1)}%
                  </span>
                </div>
              )}
              <div className="rounded-xl border divide-y" style={{ borderColor: 'var(--border-subtle)' }}>
                {[...snaps].reverse().map((s) => (
                  <div key={s.id} className="px-3 py-2 flex items-center justify-between text-xs">
                    <div>
                      <span className="font-medium tabular-nums">{s.snapshot_date}</span>
                      <span className="ml-2 text-[10px] uppercase" style={{ color: 'var(--text-muted)' }}>
                        {s.source}
                      </span>
                    </div>
                    <span className="font-semibold tabular-nums">
                      <SensitiveValue kind="money" currency={account.currency} amountMinor={s.balance_minor} />
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
