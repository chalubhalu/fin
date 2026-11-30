import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Landmark, X } from 'lucide-react';
import { apiRequest, ApiError } from '../../lib/api-client';
import { DatePicker } from '../../components/ui/DatePicker';
import { validateStatementFile } from '../../lib/csv';
import { parseAmountToMinor } from '../../lib/money';
import {
  AccountDTOSchema,
  AccountsListResponseSchema,
  ConnectorCatalogResponseSchema,
  StatementCommitResponseSchema,
  StatementScanPreviewResponseSchema,
  type StatementScanPreviewResponse,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { InstitutionBadge } from '../../components/ui/InstitutionBadge';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { Button } from '../../components/ui/Button';
import { CurrencyInput } from '../../components/ui/CurrencyInput';
import { FileDropzone } from '../../components/ui/FileDropzone';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import { PlaidConnectModal } from '../accounts/PlaidConnectModal';

interface QuickAddModalProps {
  open: boolean;
  onClose: () => void;
}

type TabMode = 'plaid' | 'scan' | 'account' | 'snapshot';

const CURRENCIES = ['USD', 'CAD', 'EUR', 'GBP', 'INR', 'JPY', 'CHF', 'AUD'] as const;

export function QuickAddModal({ open, onClose }: QuickAddModalProps) {
  const queryClient = useQueryClient();
  const scope = useUiStore((s) => s.scope);
  const [tab, setTab] = useState<TabMode>('plaid');
  const [plaidModalOpen, setPlaidModalOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Universal Statement Scanner state (v0.11.0)
  const [scanFile, setScanFile] = useState<File | null>(null);
  const [scanKindHint, setScanKindHint] = useState<string>('');
  const [scanAccountId, setScanAccountId] = useState<string>('');
  const [scanning, setScanning] = useState(false);
  const [scanPreview, setScanPreview] = useState<StatementScanPreviewResponse | null>(null);
  const [committingScan, setCommittingScan] = useState(false);

  // Institution selection state for Manual Account
  const [institutionId, setInstitutionId] = useState<string>('chase');
  const [customInstName, setCustomInstName] = useState('');

  // Manual Account state (ADR-003 v2 + v0.6 multi-currency & whole-unit default)
  const [accountName, setAccountName] = useState('');
  const [maskLast4, setMaskLast4] = useState('');
  const [accountClass, setAccountClass] = useState('depository');
  const [accountSubtype, setAccountSubtype] = useState('checking');
  const [isLiability, setIsLiability] = useState(false);
  const [currency, setCurrency] = useState('USD');
  const [balanceInput, setBalanceInput] = useState('');
  const [visibility, setVisibility] = useState<'household' | 'private'>('household');

  // Snapshot state
  const [snapAccountId, setSnapAccountId] = useState('');
  const [snapDate, setSnapDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [snapBalanceInput, setSnapBalanceInput] = useState('');

  const catalogQuery = useQuery({
    queryKey: ['connectors', 'catalog'],
    queryFn: () =>
      apiRequest('/api/v1/connectors/catalog', { schema: ConnectorCatalogResponseSchema }),
    enabled: open,
  });

  const accountsQuery = useQuery({
    queryKey: ['accounts', scope],
    queryFn: () =>
      apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
    enabled: open || plaidModalOpen,
  });

  if (!open && !plaidModalOpen) return null;

  const catalogInstitutions = catalogQuery.data?.institutions ?? [];
  const hasCustomInCatalog = catalogInstitutions.some((i) => i.institution_id === 'custom');
  const displayInstitutions = hasCustomInCatalog
    ? catalogInstitutions
    : [
        ...catalogInstitutions,
        {
          institution_id: 'custom',
          display_name: 'Other / Custom',
          monogram_key: 'OT',
          allowed_domains: [],
          export_instructions: 'Upload CSV/OFX or track manually.',
        },
      ];

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['connections'] });
    void queryClient.invalidateQueries({ queryKey: ['accounts'] });
    void queryClient.invalidateQueries({ queryKey: ['net-worth'] });
    void queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    void queryClient.invalidateQueries({ queryKey: ['transactions'] });
    void queryClient.invalidateQueries({ queryKey: ['cashflow'] });
  };

  const handleCreateAccount = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    const raw = balanceInput.trim() === '' ? '0' : balanceInput;
    const parsedMinor = parseAmountToMinor(raw, currency);
    if (parsedMinor === null) {
      setError('Enter a valid numeric balance (e.g. 1250 or 1250.50).');
      return;
    }
    if (institutionId === 'custom' && !customInstName.trim()) {
      setError('Enter the custom institution name.');
      return;
    }

    try {
      await apiRequest('/api/v1/accounts/manual', {
        method: 'POST',
        body: {
          institution_id: institutionId || null,
          ...(institutionId === 'custom' ? { custom_institution_name: customInstName.trim() } : {}),
          name: accountName.trim(),
          mask_last4: maskLast4.trim() || null,
          account_class: accountClass,
          account_subtype: accountSubtype,
          is_liability: isLiability,
          currency,
          current_balance_minor: parsedMinor,
          visibility,
        },
        schema: AccountDTOSchema,
      });
      invalidateAll();
      setAccountName('');
      setMaskLast4('');
      setBalanceInput('');
      setStatusMsg('Account created successfully.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to create account.');
    }
  };

  const runScanPreview = async (file: File) => {
    setError(null);
    setStatusMsg(null);
    const validationErr = validateStatementFile(file);
    if (validationErr) {
      setError(validationErr);
      return;
    }
    const fd = new FormData();
    fd.append('file', file);
    const targetId = scanAccountId || accountsQuery.data?.accounts[0]?.id;
    if (targetId) fd.append('account_id', targetId);
    if (scanKindHint) fd.append('statement_kind_hint', scanKindHint);

    setScanning(true);
    try {
      const res = await apiRequest('/api/v1/statements/scan-preview', {
        method: 'POST',
        formData: fd,
        schema: StatementScanPreviewResponseSchema,
      });
      setScanPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to scan statement.');
    } finally {
      setScanning(false);
    }
  };

  const handleScanStatement = async (e: FormEvent) => {
    e.preventDefault();
    if (!scanFile) {
      setError('Select a .pdf, .csv, .xlsx, .ofx, or .qfx statement.');
      return;
    }
    await runScanPreview(scanFile);
  };

  const handleCommitScan = async () => {
    if (!scanPreview) return;
    const targetId = scanAccountId || accountsQuery.data?.accounts[0]?.id;
    if (!targetId) {
      setError('Create or select a target account first.');
      return;
    }
    setError(null);
    setCommittingScan(true);
    try {
      const res = await apiRequest('/api/v1/statements/commit', {
        method: 'POST',
        body: { preview_token: scanPreview.preview_token, account_id: targetId },
        schema: StatementCommitResponseSchema,
      });
      setScanPreview(null);
      setScanFile(null);
      invalidateAll();
      void queryClient.invalidateQueries({ queryKey: ['inbox'] });
      setStatusMsg(
        `Committed ${res.inserted_txns} transaction(s) and ${res.updated_holdings} holding(s) (${res.skipped_duplicates} duplicate(s) skipped).`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to commit scanned statement.');
    } finally {
      setCommittingScan(false);
    }
  };

  const handleSaveSnapshot = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    const targetAcct =
      accountsQuery.data?.accounts.find((a) => a.id === snapAccountId) ??
      accountsQuery.data?.accounts[0];
    if (!targetAcct) {
      setError('Select an account first.');
      return;
    }
    const raw = snapBalanceInput.trim() === '' ? '0' : snapBalanceInput;
    const balanceMinor = parseAmountToMinor(raw, targetAcct.currency);
    if (balanceMinor === null) {
      setError('Enter a valid numeric balance.');
      return;
    }
    try {
      await apiRequest(`/api/v1/accounts/${targetAcct.id}/snapshots`, {
        method: 'POST',
        body: {
          snapshot_date: snapDate,
          balance_minor: balanceMinor,
          holdings: null,
        },
      });
      invalidateAll();
      setSnapBalanceInput('');
      setStatusMsg('Balance snapshot saved.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to save snapshot.');
    }
  };

  const inputCls =
    'w-full rounded-lg border px-3 py-2 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400';

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Connect Institution or Import Statement"
        >
      <div
        className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-[14px] border p-6 space-y-5"
        style={{
          backgroundColor: 'var(--bg-surface)',
          borderColor: 'var(--border-subtle)',
          boxShadow: 'var(--shadow-popover)',
        }}
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">Connect Institution &amp; Import Data</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg cursor-pointer"
            style={{ color: 'var(--text-muted)' }}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Tabs */}
        <div
          className="inline-flex flex-wrap rounded-lg p-1 border"
          style={{
            backgroundColor: 'var(--bg-surface-subtle)',
            borderColor: 'var(--border-subtle)',
          }}
        >
          {(
            [
              { id: 'plaid', label: 'Connect via Plaid' },
              { id: 'scan', label: 'Statement PDF / CSV' },
              { id: 'account', label: 'Manual Account' },
              { id: 'snapshot', label: 'Balance Snapshot' },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setTab(t.id);
                setError(null);
                setStatusMsg(null);
              }}
              className="px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer"
              style={
                tab === t.id
                  ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)' }
                  : { color: 'var(--text-secondary)' }
              }
            >
              {t.label}
            </button>
          ))}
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
        {statusMsg && (
          <div
            className="rounded-lg px-3 py-2 text-xs font-medium flex items-center justify-between"
            style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
          >
            <span>{statusMsg}</span>
          </div>
        )}

        {tab === 'plaid' && (
          <div
            className="rounded-xl border p-5 space-y-4"
            style={{
              borderColor: 'var(--border-subtle)',
              backgroundColor: 'var(--bg-surface-subtle)',
            }}
          >
            <div className="flex items-start gap-3">
              <div
                className="p-2.5 rounded-xl shrink-0"
                style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
              >
                <Landmark className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h3 className="text-sm font-semibold">Per-Profile Plaid Link</h3>
                <p className="text-xs leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
                  Securely connect banks, credit cards, and brokerages for live balances,
                  transactions, and investment holdings. Supports linking to existing accounts to
                  preserve history or creating new ones — with independent Trial allowances per
                  partner profile.
                </p>
              </div>
            </div>
            <div className="flex justify-end">
              <Button
                type="button"
                variant="primary"
                data-testid="quick-add-launch-plaid"
                onClick={() => {
                  setPlaidModalOpen(true);
                  onClose();
                }}
              >
                Launch Plaid Connect
              </Button>
            </div>
          </div>
        )}

        {tab === 'scan' && (
          <div className="space-y-4">
            <div
              className="rounded-xl border px-3.5 py-2.5 text-xs"
              style={{
                borderColor: 'var(--border-subtle)',
                backgroundColor: 'var(--bg-surface-subtle)',
                color: 'var(--text-secondary)',
              }}
            >
              Local-only table-aware PDF &amp; CSV/OFX scanner (`pdfplumber`). Drop a bank,
              credit/debit card, or brokerage/401(k)/HSA/529 statement to extract balances,
              transactions, and holdings before committing.
            </div>

            <form onSubmit={handleScanStatement} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">Target Account</label>
                  <select
                    value={scanAccountId || accountsQuery.data?.accounts[0]?.id || ''}
                    onChange={(e) => setScanAccountId(e.target.value)}
                    className={inputCls}
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  >
                    {(accountsQuery.data?.accounts ?? []).length === 0 ? (
                      <option value="">No accounts yet (create Manual Account first)</option>
                    ) : (
                      (accountsQuery.data?.accounts ?? []).map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name} ({a.currency})
                        </option>
                      ))
                    )}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Statement Type</label>
                  <select
                    value={scanKindHint}
                    onChange={(e) => setScanKindHint(e.target.value)}
                    className={inputCls}
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                  >
                    <option value="">Auto-detect (Bank / Card / Portfolio)</option>
                    <option value="bank">Bank Checking / Savings</option>
                    <option value="credit_card">Credit / Debit Card</option>
                    <option value="portfolio">Brokerage / 401(k) / HSA / 529</option>
                  </select>
                </div>
              </div>

              <FileDropzone
                accept=".pdf,.csv,.xlsx,.ofx,.qfx"
                selectedFile={scanFile}
                disabled={scanning}
                testId="statement-file-dropzone"
                label={
                  scanning
                    ? 'Scanning statement with pdfplumber...'
                    : 'Drag & drop .pdf, .csv, .xlsx, .ofx, or .qfx statement, or click to browse'
                }
                hint="Supports Bank, Credit/Debit Card, and Brokerage/401(k)/HSA/529 statements (max 10 MB)"
                onFileSelect={(file) => {
                  setScanFile(file);
                  setScanPreview(null);
                  setError(null);
                  if (file) void runScanPreview(file);
                }}
              />

              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  loading={scanning}
                  data-testid="scan-statement-btn"
                >
                  Scan &amp; Preview Statement
                </Button>
              </div>
            </form>

            {scanPreview && (
              <div
                data-testid="statement-preview-panel"
                className="rounded-xl border p-4 space-y-3"
                style={{
                  borderColor: 'var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface-subtle)',
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span
                      className="rounded-full px-2.5 py-0.5 font-semibold uppercase"
                      style={{
                        backgroundColor: 'var(--brand-subtle)',
                        color: 'var(--brand-primary)',
                      }}
                    >
                      {scanPreview.statement_kind.replace('_', ' ')}
                    </span>
                    {scanPreview.detected_institution && (
                      <span className="font-medium capitalize">
                        {scanPreview.detected_institution}
                      </span>
                    )}
                    {scanPreview.statement_date && (
                      <span style={{ color: 'var(--text-muted)' }}>
                        · {scanPreview.statement_date}
                      </span>
                    )}
                  </div>
                  {scanPreview.ending_balance_minor !== null &&
                    scanPreview.ending_balance_minor !== undefined && (
                      <div className="text-xs font-semibold">
                        Ending Balance:{' '}
                        <SensitiveValue
                          kind="money"
                          amountMinor={scanPreview.ending_balance_minor}
                        />
                      </div>
                    )}
                </div>

                <div className="flex flex-wrap gap-3 text-[11px]" style={{ color: 'var(--text-secondary)' }}>
                  <span>Parser: {scanPreview.diagnostics.parser}</span>
                  <span>· {scanPreview.diagnostics.page_count} page(s)</span>
                  <span>· {scanPreview.diagnostics.raw_line_count} line(s)</span>
                  <span>· {scanPreview.diagnostics.extracted_tx_count} txn(s)</span>
                  <span>· {scanPreview.diagnostics.extracted_holding_count} holding(s)</span>
                </div>

                {scanPreview.diagnostics.warnings.length > 0 && (
                  <ul className="text-xs list-disc pl-4" style={{ color: 'var(--status-stale)' }}>
                    {scanPreview.diagnostics.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                )}

                {scanPreview.transactions.length > 0 && (
                  <div
                    className="max-h-40 overflow-auto rounded border"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <table className="w-full text-xs tabular-nums">
                      <tbody>
                        {scanPreview.transactions.slice(0, 12).map((t, idx) => (
                          <tr
                            key={idx}
                            className="border-t"
                            style={{ borderColor: 'var(--border-subtle)' }}
                          >
                            <td className="px-2 py-1">{t.posted_date}</td>
                            <td className="px-2 py-1 truncate max-w-[180px]">{t.description}</td>
                            <td className="px-2 py-1 text-right">
                              <SensitiveValue kind="money" amountMinor={t.amount_minor} />
                            </td>
                            <td className="px-2 py-1 text-right" style={{ color: 'var(--text-muted)' }}>
                              {t.is_duplicate ? 'Dup' : t.suggested_category ?? 'New'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {scanPreview.holdings.length > 0 && (
                  <div
                    className="max-h-40 overflow-auto rounded border"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface)',
                    }}
                  >
                    <table className="w-full text-xs tabular-nums">
                      <tbody>
                        {scanPreview.holdings.slice(0, 12).map((h, idx) => (
                          <tr
                            key={idx}
                            className="border-t"
                            style={{ borderColor: 'var(--border-subtle)' }}
                          >
                            <td className="px-2 py-1 font-semibold">{h.symbol}</td>
                            <td className="px-2 py-1 truncate max-w-[180px]">{h.name ?? '—'}</td>
                            <td className="px-2 py-1 text-right">{h.quantity_decimal} sh</td>
                            <td className="px-2 py-1 text-right">
                              <SensitiveValue kind="money" amountMinor={h.market_value_minor} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="flex justify-end">
                  <Button
                    type="button"
                    variant="primary"
                    loading={committingScan}
                    onClick={handleCommitScan}
                    data-testid="commit-statement-btn"
                  >
                    Commit to Account
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'account' && (
          <div className="space-y-3">
            <div className="text-xs font-medium">Priority &amp; Custom Institutions</div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {displayInstitutions.map((inst) => (
                <button
                  key={inst.institution_id}
                  type="button"
                  onClick={() => {
                    setInstitutionId(inst.institution_id);
                  }}
                  className="flex items-center gap-2 rounded-lg border p-2 text-left text-xs cursor-pointer"
                  style={{
                    borderColor:
                      institutionId === inst.institution_id
                        ? 'var(--brand-primary)'
                        : 'var(--border-subtle)',
                    backgroundColor:
                      institutionId === inst.institution_id ? 'var(--brand-subtle)' : 'transparent',
                  }}
                >
                  <InstitutionBadge
                    institutionId={inst.institution_id}
                    customName={inst.institution_id === 'custom' ? customInstName : undefined}
                    size="sm"
                  />
                  <span className="font-medium truncate">{inst.display_name}</span>
                </button>
              ))}
            </div>

            {institutionId === 'custom' && (
              <div>
                <label className="block text-xs font-medium mb-1" htmlFor="custom-inst-name">
                  Custom Institution Name
                </label>
                <input
                  id="custom-inst-name"
                  type="text"
                  required
                  placeholder="e.g. N26 Europe, Wealthfront, Fidelity"
                  value={customInstName}
                  onChange={(e) => setCustomInstName(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)' }}
                />
              </div>
            )}
          </div>
        )}

        {tab === 'account' && (
          <form onSubmit={handleCreateAccount} className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <TextInput
                label="Account Name"
                required
                placeholder="Chase Sapphire / SFCU Checking"
                value={accountName}
                onChange={(e) => setAccountName(e.target.value)}
              />
              <TextInput
                label="Last 4 Digits (Optional)"
                maxLength={4}
                placeholder="4821"
                value={maskLast4}
                onChange={(e) => setMaskLast4(e.target.value.replace(/\D/g, ''))}
              />
              <Select
                label="Account Class"
                value={accountClass}
                onChange={(e) => {
                  const cls = e.target.value;
                  setAccountClass(cls);
                  setIsLiability(cls === 'credit' || cls === 'loan');
                }}
              >
                <option value="depository">Cash &amp; Banking</option>
                <option value="credit">Credit Card</option>
                <option value="investment">Taxable Brokerage</option>
                <option value="retirement">Retirement (IRA / 401k)</option>
                <option value="hsa">HSA (HealthEquity)</option>
                <option value="529">529 Education (my529)</option>
                <option value="crypto">Crypto</option>
                <option value="loan">Loan / Liability</option>
                <option value="real_asset">Real Asset / Property</option>
              </Select>
              <div className="grid grid-cols-3 gap-2">
                <Select
                  label="Currency"
                  aria-label="Currency"
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                >
                  {CURRENCIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
                <div className="col-span-2">
                  <CurrencyInput
                    label={`Current Balance (${currency})`}
                    currency={currency}
                    placeholder="0"
                    value={balanceInput}
                    onValueChange={setBalanceInput}
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium">Visibility:</span>
                <SegmentedControl
                  ariaLabel="Account visibility"
                  value={visibility}
                  onChange={setVisibility}
                  options={[
                    { value: 'household', label: 'Household' },
                    { value: 'private', label: 'Private' },
                  ]}
                />
              </div>

              <Button type="submit" variant="primary">
                Create Account
              </Button>
            </div>
          </form>
        )}

        {tab === 'snapshot' && (
          <form onSubmit={handleSaveSnapshot} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Account</label>
                <select
                  value={snapAccountId || accountsQuery.data?.accounts[0]?.id || ''}
                  onChange={(e) => setSnapAccountId(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-surface)' }}
                >
                  {(accountsQuery.data?.accounts ?? []).map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.currency})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">As-Of Date</label>
                <DatePicker
                  value={snapDate}
                  onChange={setSnapDate}
                  ariaLabel="As-Of Date"
                  required
                  className="w-full"
                />
              </div>
              <CurrencyInput
                label="Balance"
                placeholder="0"
                value={snapBalanceInput}
                onValueChange={setSnapBalanceInput}
              />
            </div>
            <div className="flex justify-end">
              <Button type="submit" variant="primary">
                Save Snapshot
              </Button>
            </div>
          </form>
        )}
        </div>
        </div>
      )}

      <PlaidConnectModal
        open={plaidModalOpen}
        onClose={() => setPlaidModalOpen(false)}
        existingAccounts={accountsQuery.data?.accounts ?? []}
      />
    </>
  );
}
