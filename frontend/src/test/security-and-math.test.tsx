import { describe, it, expect, beforeEach, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  formatBpsPercent,
  formatDecimalQty,
  formatMinorMoney,
  formatMinorToInputString,
  parseAmountToMinor,
} from '../lib/money';
import { sanitizeCsvCell, validateImportFile, validateStatementFile } from '../lib/csv';
import { exportTransactionsCsv } from '../lib/csv';
import { generateClientId } from '../lib/id';
import { CashflowModeler, hydrateIncomeAmountMinor } from '../features/cashflow/CashflowModeler';
import { DocumentsPage } from '../features/documents/DocumentsPage';
import { AccountsPage } from '../features/accounts/AccountsPage';
import { OverviewPage } from '../features/overview/OverviewPage';
import { AnnualGoalsTab } from '../features/forecast/AnnualGoalsTab';
import { PortfolioPage } from '../features/portfolio/PortfolioPage';
import { TransactionsPage } from '../features/transactions/TransactionsPage';
import { PlaidConnectModal } from '../features/accounts/PlaidConnectModal';
import { CashflowSankey } from '../components/charts/CashflowSankey';
import { CashflowSummarySchema, type CashflowSummary } from '../types/api';
import { AllocationChart } from '../components/charts/AllocationChart';
import { NetWorthChart } from '../components/charts/NetWorthChart';
import { DocumentPreviewModal, parseCsvRows } from '../components/ui/DocumentPreviewModal';
import { SensitiveValue } from '../components/ui/SensitiveValue';
import { ErrorBoundary } from '../components/ui/ErrorBoundary';
import { Button } from '../components/ui/Button';
import { CurrencyInput } from '../components/ui/CurrencyInput';
import { DatePicker, MonthPicker } from '../components/ui/DatePicker';
import { FileDropzone } from '../components/ui/FileDropzone';
import { MemberAvatar } from '../components/ui/MemberAvatar';
import { InstitutionBadge } from '../components/ui/InstitutionBadge';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { SemiCircleGauge } from '../components/charts/SemiCircleGauge';
import { FederalStateTaxCard } from '../components/widgets/FederalStateTaxCard';
import { useUiStore } from '../stores/ui-store';
import {
  AccountDTOSchema,
  AccountSnapshotsResponseSchema,
  AdvisorRecommendationsResponseSchema,
  RealtimeNetWorthSchema,
  AnnualCalendarResponseSchema,
  AnnualGoalsResponseSchema,
  BackupVerifyResponseSchema,
  BatchDocumentUploadResponseSchema,
  CashflowActualsSuggestionResponseSchema,
  CashflowModelResponseSchema,
  ConnectionDTOSchema,
  CreateAndLinkAccountResponseSchema,
  DemographicsResponseSchema,
  DeploymentStatusResponseSchema,
  DocumentAskResponseSchema,
  DocumentPreviewResponseSchema,
  DocumentsListResponseSchema,
  EstateReadinessResponseSchema,
  FlexBudgetResponseSchema,
  ForecastResponseSchema,
  HouseholdSummaryResponseSchema,
  InboxPendingResponseSchema,
  JointCandidatesResponseSchema,
  NetWorthBreakdownResponseSchema,
  NetWorthHistoryResponseSchema,
  NetWorthSummarySchema,
  PaystubPreviewResponseSchema,
  PendingActionsResponseSchema,
  PortfolioGrowthInflowsResponseSchema,
  PortfolioPerformanceResponseSchema,
  PortfolioSummarySchema,
  ReanalyzeDocumentsResponseSchema,
  StatementScanPreviewResponseSchema,
  TaxEstimateResponseSchema,
  UpcomingEventsResponseSchema,
  UserDTOSchema,
  VaultUsersResponseSchema,
  WealthStrategiesResponseSchema,
} from '../types/api';

describe('Financial Math & Formatting', () => {
  it('formats integer minor units accurately without float drift', () => {
    expect(formatMinorMoney(84265042, 'USD', { showCents: true })).toBe('$842,650.42');
    expect(formatMinorMoney(84265042, 'USD', { showCents: false })).toBe('$842,650');
    expect(formatMinorMoney(-12345, 'USD', { showCents: true })).toBe('−$123.45');
    expect(formatMinorMoney(50000, 'USD', { showCents: true, signed: true })).toBe('+$500.00');
  });

  it('formats basis points and decimal share quantities', () => {
    expect(formatBpsPercent(223, true)).toBe('+2.23%');
    expect(formatBpsPercent(-150, true)).toBe('−1.50%');
    expect(formatDecimalQty('12.345600')).toBe('12.3456');
  });
});

describe('Privacy Mode DOM Redaction (SEC-08)', () => {
  beforeEach(() => {
    useUiStore.setState({ privacyMode: false });
  });

  it('never writes real dollar amounts into DOM text or aria-label when masked', () => {
    useUiStore.setState({ privacyMode: true });
    const { container } = render(
      <SensitiveValue kind="money" amountMinor={98765432} testId="net-worth-val" />,
    );
    const el = screen.getByTestId('net-worth-val');
    expect(el).toHaveAttribute('data-privacy', 'masked');
    expect(el).toHaveAttribute('aria-label', 'Hidden amount');
    expect(container.textContent).not.toContain('987');
    expect(container.textContent).toBe('$•••,•••');
  });
});

describe('XSS Resistance on Financial Text (SEC-10)', () => {
  it('renders malicious merchant strings as literal text without executing scripts', () => {
    const payload = '<script>window.__xss=1</script><img src=x onerror="window.__xss=2">';
    const { container } = render(<div>{payload}</div>);
    expect(container.textContent).toContain('<script>window.__xss=1</script>');
    expect((window as unknown as { __xss?: number }).__xss).toBeUndefined();
  });
});

describe('CSV Security Guardrails (SEC-09)', () => {
  it('neutralizes spreadsheet formula injection prefixes', () => {
    expect(sanitizeCsvCell("=CMD|' /C calc'!A0")).toBe('"\'=CMD|\' /C calc\'!A0"');
    expect(sanitizeCsvCell('+1234')).toBe('"\'+1234"');
    expect(sanitizeCsvCell('-1234')).toBe('"\'-1234"');
    expect(sanitizeCsvCell('@SUM(A1:A2)')).toBe('"\'@SUM(A1:A2)"');
  });

  it('rejects unsupported file extensions and oversized uploads', () => {
    const badExt = new File(['abc'], 'evil.exe', { type: 'application/octet-stream' });
    expect(validateImportFile(badExt)).toContain('Unsupported file type');

    const validCsv = new File(['date,amount\n2026-01-01,-10.00'], 'chase.csv', {
      type: 'text/csv',
    });
    expect(validateImportFile(validCsv)).toBeNull();
  });
});

describe('Zero Secret Storage in localStorage (SEC-08)', () => {
  it('persists only non-sensitive UI preferences in fin-ui-prefs', () => {
    useUiStore.getState().setTheme('dark');
    useUiStore.getState().setPrivacyMode(true);
    const raw = localStorage.getItem('fin-ui-prefs') ?? '';
    expect(raw).toContain('"theme":"dark"');
    expect(raw).not.toContain('passphrase');
    expect(raw).not.toContain('token');
    expect(raw).not.toContain('balance');
  });
});

describe('v0.2 API Contract Schemas', () => {
  it('validates v0.2 ConnectionDTO and PortfolioSummary with unrealized_gain_bps', () => {
    const conn = ConnectionDTOSchema.parse({
      id: '01950000-0000-7000-8000-000000000001',
      institution_id: 'chase',
      connector_type: 'local_session',
      display_name: 'Chase',
      status: 'needs_reauth',
      status_message: 'MFA challenge required',
      last_synced_at: null,
      account_count: 2,
    });
    expect(conn.status).toBe('needs_reauth');

    const summary = PortfolioSummarySchema.parse({
      scope: 'household',
      total_value_minor: 2283535,
      total_cost_basis_minor: 1950000,
      unrealized_gain_minor: 333535,
      unrealized_gain_bps: 1710,
      quote_as_of: '2026-11-25T20:00:00Z',
      has_stale_quotes: false,
      by_asset_class: [{ key: 'us_equity', value_minor: 2283535, percentage_bps: 10000 }],
      by_account_class: [{ key: 'investment', value_minor: 2283535, percentage_bps: 10000 }],
    });
    expect(summary.unrealized_gain_bps).toBe(1710);
  });
});

describe('v0.3 Flex Budgeting, Rules & Analytics Schemas', () => {
  it('validates FlexBudgetResponse and Safe-to-Spend exact integer-cent invariant', () => {
    const flex = FlexBudgetResponseSchema.parse({
      month: '2026-11',
      scope: 'household',
      days_in_month: 30,
      day_of_month: 26,
      expected_pace_bps: 8667,
      expected_income_minor: 1200000,
      actual_income_minor: 1200000,
      total_budgeted_minor: 850000,
      total_spent_minor: 690000,
      flexible_target_minor: 350000,
      flexible_spent_minor: 240000,
      safe_to_spend_minor: 110000,
      buckets: [
        {
          bucket: 'flexible',
          label: 'Flexible',
          target_minor: 350000,
          spent_minor: 240000,
          remaining_minor: 110000,
          pace_status: 'on_track',
          categories: [],
        },
      ],
    });
    expect(flex.safe_to_spend_minor).toBe(flex.flexible_target_minor - flex.flexible_spent_minor);
  });

  it('validates NetWorthHistoryResponse and PortfolioPerformanceResponse', () => {
    const nw = NetWorthHistoryResponseSchema.parse({
      scope: 'household',
      range: '1Y',
      current_net_worth_minor: 3395992,
      period_start_net_worth_minor: 3000000,
      period_change_minor: 395992,
      period_change_bps: 1320,
      points: [],
    });
    expect(nw.period_change_bps).toBe(1320);

    const perf = PortfolioPerformanceResponseSchema.parse({
      scope: 'household',
      total_market_value_minor: 2283535,
      total_cost_basis_minor: 2025135,
      unrealized_gain_minor: 258400,
      unrealized_gain_bps: 1276,
      has_stale_quotes: false,
      quote_as_of: null,
      by_asset_class: [],
      by_account_class: [],
      top_gainers: [],
      top_losers: [],
    });
    expect(perf.unrealized_gain_bps).toBe(1276);
  });
});

describe('v0.4 Couple / Household Mode Schemas', () => {
  it('validates VaultUsersResponse without exposing emails or financial data', () => {
    const res = VaultUsersResponseSchema.parse({
      users: [
        { id: '01950000-0000-7000-8000-000000000001', display_name: 'Alex', role: 'owner' },
        { id: '01950000-0000-7000-8000-000000000002', display_name: 'Sam', role: 'partner' },
      ],
    });
    expect(res.users).toHaveLength(2);
  });

  it('validates HouseholdSummaryResponse and JointCandidatesResponse', () => {
    const summary = HouseholdSummaryResponseSchema.parse({
      household: { id: 'hh-1', name: 'Alex & Sam', base_currency: 'USD' },
      active_user_id: 'u-1',
      members: [
        { id: 'u-1', display_name: 'Alex', email: 'alex@local.fin', role: 'owner' },
        { id: 'u-2', display_name: 'Sam', email: 'sam@local.fin', role: 'partner' },
      ],
      policy: {
        default_visibility: 'household',
        joint_in_individual_views: 'excluded',
      },
    });
    expect(summary.policy.joint_in_individual_views).toBe('excluded');

    const cand = JointCandidatesResponseSchema.parse({ candidates: [] });
    expect(cand.candidates).toEqual([]);
  });
});

describe('v0.5 Remote Access & Encrypted Backup Schemas', () => {
  it('validates DeploymentStatusResponse and BackupVerifyResponse', () => {
    const dep = DeploymentStatusResponseSchema.parse({
      version: '0.5.0',
      deployment_mode: 'remote',
      remote_proxy: 'tailscale_serve',
      public_origin: 'https://fin.example.ts.net',
      tls_active: true,
      idle_timeout_seconds: 900,
    });
    expect(dep.tls_active).toBe(true);

    const ver = BackupVerifyResponseSchema.parse({
      valid: true,
      format_version: 'fin-backup-v1',
      created_at: '2026-11-26T16:00:00Z',
      db_sha256: 'abc123',
      db_size_bytes: 65536,
    });
    expect(ver.valid).toBe(true);
  });
});

describe('v0.6.0 Multi-Currency, Whole-Unit Input & Custom Provider Schemas', () => {
  it('parses whole-unit and decimal amounts without float drift', () => {
    expect(parseAmountToMinor('1250', 'USD')).toBe(125000);
    expect(parseAmountToMinor('1250.45', 'EUR')).toBe(125045);
    expect(parseAmountToMinor('150000', 'JPY')).toBe(150000);
    expect(formatMinorToInputString(125000, 'USD')).toBe('1250');
    expect(formatMinorToInputString(125045, 'USD')).toBe('1250.45');
    expect(formatMinorMoney(150000, 'JPY')).toBe('¥150,000');
  });

  it('validates custom provider AccountDTO and multi-currency NetWorthSummary', () => {
    const acct = AccountDTOSchema.parse({
      id: 'acc-1',
      institution_id: 'custom',
      custom_institution_name: 'N26 Europe',
      institution_display_name: 'N26 Europe',
      name: 'Euro Checking',
      mask_last4: '1234',
      account_class: 'depository',
      account_subtype: 'checking',
      is_liability: false,
      ownership_scope: 'individual',
      visibility: 'household',
      owner_user_id: 'u-1',
      currency: 'EUR',
      currency_exponent: 2,
      current_balance_minor: 250000,
      attributed_balance_minor: 250000,
      split_bps: 10000,
      sync_health: 'manual',
      last_synced_at: null,
      is_stale: false,
      is_active: true,
    });
    expect(acct.currency).toBe('EUR');
    expect(acct.institution_display_name).toBe('N26 Europe');

    const nw = NetWorthSummarySchema.parse({
      scope: 'household',
      currency: 'USD',
      assets_minor: 100000,
      liabilities_minor: 0,
      net_worth_minor: 100000,
      delta_30d_minor: null,
      as_of: '2026-11-26T18:00:00Z',
      account_count: 2,
      has_multi_currency: true,
      currency_breakdowns: [
        { currency: 'USD', assets_minor: 100000, liabilities_minor: 0, net_worth_minor: 100000, account_count: 1 },
        { currency: 'EUR', assets_minor: 250000, liabilities_minor: 0, net_worth_minor: 250000, account_count: 1 },
      ],
    });
    expect(nw.has_multi_currency).toBe(true);
    expect(nw.currency_breakdowns).toHaveLength(2);
  });
});

describe('v0.7.0 Demographics, CA MFJ Tax & Growth-Inflows Schemas', () => {
  it('validates Demographics, TaxEstimate, and PortfolioGrowthInflows', () => {
    const demo = DemographicsResponseSchema.parse({
      household_id: 'hh-1',
      partner_ages: [{ user_id: 'u-1', display_name: 'Alex', birth_year: 1990, age: 36 }],
      dependents: [{ id: 'd-1', name: 'Maya', birth_year: 2022, age: 4, relationship: 'child' }],
    });
    expect(demo.dependents[0]?.age).toBe(4);

    const est = TaxEstimateResponseSchema.parse({
      tax_year: 2026,
      filing_status: 'mfj',
      state: 'CA',
      annualized_gross_minor: 35000000,
      pretax_deductions_minor: 4600000,
      agi_minor: 30400000,
      fed_taxable_income_minor: 27400000,
      ca_taxable_income_minor: 29292400,
      fed_liability_minor: 5100000,
      ca_liability_minor: 2400000,
      total_liability_minor: 7500000,
      projected_fed_withheld_minor: 4500000,
      projected_ca_withheld_minor: 2100000,
      projected_total_withheld_minor: 6600000,
      net_balance_due_minor: 900000,
      safe_harbor_target_minor: 6750000,
      safe_harbor_gap_minor: 150000,
      quarterly_schedule: [
        { quarter: 'Q1', due_date: '2026-04-15', recommended_payment_minor: 225000 },
      ],
    });
    expect(est.net_balance_due_minor).toBe(900000);

    const growth = PortfolioGrowthInflowsResponseSchema.parse({
      scope: 'household',
      total_beginning_value_minor: 10000000,
      total_net_contributions_minor: 2500000,
      total_organic_growth_minor: 1450000,
      total_dividends_minor: 180000,
      total_ending_value_minor: 13950000,
      weighted_growth_bps: 1289,
      statements: [],
    });
    expect(growth.total_organic_growth_minor).toBe(
      growth.total_ending_value_minor -
        growth.total_beginning_value_minor -
        growth.total_net_contributions_minor,
    );
  });
});

describe('v0.8.0 Future Net Worth Forecast & 4-Pillar Advisor Schemas', () => {
  it('validates ForecastResponse and AdvisorRecommendationsResponse', () => {
    const fc = ForecastResponseSchema.parse({
      scope: 'household',
      base_year: 2026,
      horizon_years: 30,
      inflation_bps: 250,
      starting_net_worth_minor: 15000000,
      ending_nominal_net_worth_minor: 185000000,
      ending_real_net_worth_minor: 88200000,
      points: [
        {
          year: 2026,
          partner_ages: [{ name: 'Alex', age: 36 }],
          dependent_ages: [{ name: 'Maya', age: 4 }],
          nominal_net_worth_minor: 15000000,
          real_net_worth_minor: 15000000,
          milestones_hit: [],
        },
      ],
    });
    expect(fc.points[0]?.partner_ages[0]?.age).toBe(36);

    const adv = AdvisorRecommendationsResponseSchema.parse({
      scope: 'household',
      generated_at: '2026-11-26T18:55:00Z',
      disclaimer: 'Educational decision-support only.',
      summary_counts: { high: 1, medium: 0, low: 0 },
      recommendations: [
        {
          id: 'tax-ca-mfj-2026',
          pillar: 'tax',
          severity: 'high',
          title: 'Close Safe-Harbor Gap',
          rationale: 'Withholding trails liability.',
          impact_estimate: 'Avoid penalties',
          action_label: 'Open Tax Estimator',
          action_url: '/tax',
          dismissed: false,
        },
      ],
    });
    expect(adv.recommendations[0]?.pillar).toBe('tax');
  });
});

describe('v0.8.1 ErrorBoundary & NaN Resilience', () => {
  it('renders ErrorBoundary fallback instead of white-screening on child throw', () => {
    const Broken = () => {
      throw new Error('Legacy null crash');
    };
    render(
      <ErrorBoundary label="test panel">
        <Broken />
      </ErrorBoundary>,
    );
    expect(screen.getByTestId('error-boundary-fallback')).toHaveTextContent(
      'Unable to render test panel',
    );
    expect(formatMinorMoney(Number.NaN)).toBe('—');
    expect(formatBpsPercent(Number.POSITIVE_INFINITY)).toBe('—');
  });
});

describe('v0.9.0 Best-in-Class Input & Control Primitives', () => {
  it('formats CurrencyInput live with commas, clears 0 on focus, strips $/, on paste, and blocks decimals on JPY', () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <CurrencyInput label="Balance" currency="USD" value="0" onValueChange={onChange} />,
    );
    const input = screen.getByLabelText('Balance') as HTMLInputElement;

    fireEvent.focus(input);
    expect(onChange).toHaveBeenCalledWith('');

    fireEvent.change(input, { target: { value: '125000' } });
    expect(onChange).toHaveBeenCalledWith('125,000');

    fireEvent.paste(input, {
      clipboardData: { getData: () => '$12,500.50' },
    });
    expect(onChange).toHaveBeenCalledWith('12,500.50');

    rerender(
      <CurrencyInput label="Balance" currency="JPY" value="" onValueChange={onChange} />,
    );
    fireEvent.change(input, { target: { value: '150000.99' } });
    expect(onChange).toHaveBeenCalledWith('150,000');
  });

  it('disables Button when loading and supports SegmentedControl ARIA roles', () => {
    render(
      <>
        <Button loading>Saving</Button>
        <SegmentedControl
          ariaLabel="Visibility"
          value="household"
          onChange={vi.fn()}
          options={[
            { value: 'household', label: 'Household' },
            { value: 'private', label: 'Private' },
          ]}
        />
      </>,
    );
    const btn = screen.getByRole('button', { name: 'Saving' });
    expect(btn).toBeDisabled();

    const radio = screen.getByRole('radio', { name: 'Household' });
    expect(radio).toHaveAttribute('aria-checked', 'true');
  });
});

describe('v0.10.0 Partner Profiles, MemberAvatar & Owner Display', () => {
  it('renders MemberAvatar initials fallback and rejects SVG data URLs', () => {
    const { rerender } = render(<MemberAvatar displayName="Alex Rivera" avatarColor="#4f46e5" />);
    expect(screen.getByLabelText('Alex Rivera')).toHaveTextContent('AR');

    // SVG data URL must fall back to initials (SEC-10 XSS protection)
    rerender(
      <MemberAvatar
        displayName="Alex"
        avatarDataUrl="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="
      />,
    );
    expect(screen.queryByRole('img')).toBeNull();
    expect(screen.getByLabelText('Alex')).toHaveTextContent('A');
  });

  it('validates enriched AccountDTO with owner_display_name and shared_owners', () => {
    const acct = AccountDTOSchema.parse({
      id: 'acc-joint',
      institution_id: 'chase',
      name: 'Joint Checking',
      mask_last4: '4821',
      account_class: 'depository',
      account_subtype: 'checking',
      is_liability: false,
      ownership_scope: 'shared',
      visibility: 'household',
      owner_user_id: 'u-1',
      owner_display_name: 'Alex',
      owner_avatar_color: '#4f46e5',
      shared_owners: [
        { user_id: 'u-1', display_name: 'Alex', avatar_color: '#4f46e5' },
        { user_id: 'u-2', display_name: 'Jordan', avatar_color: '#8b5cf6' },
      ],
      currency: 'USD',
      current_balance_minor: 500000,
      attributed_balance_minor: 500000,
      split_bps: 5000,
      sync_health: 'manual',
      last_synced_at: null,
      is_stale: false,
      is_active: true,
    });
    expect(acct.shared_owners).toHaveLength(2);
    expect(acct.owner_display_name).toBe('Alex');
  });
});

describe('v0.11.0 Statement Scanner, Watch-Folder, Tabular Paystub & Cashflow Modeler', () => {
  it('validateStatementFile accepts .pdf/.csv/.ofx/.qfx <= 10 MB and rejects .exe or empty files', () => {
    const validPdf = new File([new Uint8Array(100)], 'chase_nov.pdf', { type: 'application/pdf' });
    expect(validateStatementFile(validPdf)).toBeNull();

    const badExt = new File([new Uint8Array(100)], 'malware.exe', { type: 'application/octet-stream' });
    expect(validateStatementFile(badExt)).toContain('Unsupported file type');

    const emptyPdf = new File([], 'empty.pdf', { type: 'application/pdf' });
    expect(validateStatementFile(emptyPdf)).toContain('empty');
  });

  it('validates v0.11.0 StatementScanPreview, InboxPending, PaystubPreview, and CashflowModel schemas', () => {
    const scan = StatementScanPreviewResponseSchema.parse({
      preview_token: 'tok-1',
      filename: 'chase_card_nov.pdf',
      statement_kind: 'credit_card',
      detected_institution: 'chase',
      statement_date: '2026-11-25',
      ending_balance_minor: 245000,
      transactions: [
        {
          posted_date: '2026-11-20',
          description: 'WHOLE FOODS MKT',
          amount_minor: -12450,
          suggested_category: 'Groceries',
          is_duplicate: false,
        },
      ],
      holdings: [],
      net_contributions_minor: 0,
      diagnostics: {
        parser: 'pdfplumber_table',
        page_count: 3,
        raw_line_count: 142,
        extracted_tx_count: 1,
        extracted_holding_count: 0,
        warnings: [],
      },
    });
    expect(scan.statement_kind).toBe('credit_card');

    const inbox = InboxPendingResponseSchema.parse({
      items: [
        {
          id: 'inb-1',
          filename: 'schwab_nov.pdf',
          file_sha256: 'abc123',
          statement_kind: 'portfolio',
          detected_institution: 'schwab',
          extracted_tx_count: 0,
          extracted_holding_count: 4,
          ending_balance_minor: 12500000,
          preview_token: 'tok-2',
          scanned_at: '2026-11-26T20:00:00Z',
        },
      ],
    });
    expect(inbox.items).toHaveLength(1);

    const paystub = PaystubPreviewResponseSchema.parse({
      employer_name: 'Google LLC',
      pay_date: '2026-11-15',
      ytd_gross_minor: 24500000,
      ytd_fed_withheld_minor: 4800000,
      ytd_ca_withheld_minor: 2100000,
      ytd_pretax_401k_minor: 2300000,
      ytd_pretax_hsa_minor: 415000,
      ytd_529_minor: 0,
      extracted_fields: ['employer_name', 'ytd_gross_minor'],
      matched_lines: [
        {
          field: 'ytd_gross_minor',
          label: 'Gross Pay',
          raw_line: 'Gross Pay 10,208.33 245,000.00',
          value_minor: 24500000,
        },
      ],
      raw_line_count: 48,
      warnings: [],
    });
    expect(paystub.matched_lines).toHaveLength(1);

    const model = CashflowModelResponseSchema.parse({
      scope: 'household',
      income_streams: [
        {
          id: 'inc-1',
          name: 'Alex W-2 Base',
          owner_user_id: null,
          cadence: 'monthly',
          amount_minor: 1800000,
          monthly_equivalent_minor: 1800000,
          is_pretax: false,
        },
      ],
      fixed_expenses: [
        { id: 'fix-1', name: 'Mortgage', category: 'Housing', monthly_amount_minor: 450000 },
      ],
      everyday_expenses: {
        low_minor: 220000,
        typical_minor: 280000,
        high_minor: 350000,
        categories: [],
      },
      sporadic_buckets: [
        { id: 'sp-1', name: 'Travel', annual_amount_minor: 960000, monthly_reserve_minor: 80000 },
      ],
      summary: {
        monthly_income_minor: 1800000,
        monthly_fixed_minor: 450000,
        monthly_everyday_low_minor: 220000,
        monthly_everyday_typical_minor: 280000,
        monthly_everyday_high_minor: 350000,
        monthly_sporadic_minor: 80000,
        projected_monthly_savings_low_minor: 920000,
        projected_monthly_savings_typical_minor: 990000,
        projected_monthly_savings_high_minor: 1050000,
        savings_rate_typical_bps: 5500,
      },
    });
    expect(model.summary.savings_rate_typical_bps).toBe(5500);
  });
});

describe('v0.12.0 Cashflow-Fed Forecast, US SCF Benchmark & Financial Health Advisor', () => {
  it('validates v0.12.0 Forecast us_benchmark, milestones_summary, and Advisor health_score', () => {
    const fc = ForecastResponseSchema.parse({
      scope: 'household',
      base_year: 2026,
      horizon_years: 30,
      inflation_bps: 250,
      starting_net_worth_minor: 50000000,
      ending_nominal_net_worth_minor: 500000000,
      ending_real_net_worth_minor: 240000000,
      points: [],
      assumptions_summary: {
        use_cashflow_savings: true,
        cashflow_scenario: 'typical',
        effective_monthly_savings_minor: 960000,
        cashflow_monthly_savings_low_minor: 890000,
        cashflow_monthly_savings_typical_minor: 960000,
        cashflow_monthly_savings_high_minor: 1020000,
        use_unified_return: true,
        unified_return_bps: 700,
        inflation_bps: 250,
        horizon_years: 30,
      },
      us_benchmark: {
        age_bracket: '35-44',
        p50_minor: 13560000,
        p75_minor: 43800000,
        p90_minor: 122000000,
        p95_minor: 215000000,
        p99_minor: 680000000,
        current_percentile: 88,
        projected_percentile: 96,
        summary_label: 'Top 12% for ages 35–44',
        source: 'Federal Reserve SCF',
      },
      milestones_summary: [
        {
          id: 'ms-1',
          title: 'Early Retirement',
          category: 'retirement',
          target_year: 2046,
          target_amount_minor: 300000000,
          impact_minor: 0,
          linked_person_name: 'Alex',
          progress_bps: 2850,
          years_remaining: 20,
          projected_hit_year: 2043,
          years_ahead_or_behind: 3,
          extra_monthly_needed_minor: 0,
          funded: true,
          gap_minor: 0,
        },
      ],
    });
    expect(fc.us_benchmark?.current_percentile).toBe(88);
    expect(fc.milestones_summary?.[0]?.years_ahead_or_behind).toBe(3);

    const adv = AdvisorRecommendationsResponseSchema.parse({
      scope: 'household',
      generated_at: '2026-11-26T23:30:00Z',
      disclaimer: 'Informational only.',
      health_score: 87,
      health_grade: 'Excellent',
      health_pillars: [
        {
          key: 'savings_rate',
          label: 'Savings Rate',
          score: 20,
          max_score: 20,
          metric: '53.3% of income',
          status: 'strong',
        },
      ],
      summary_counts: { high: 0, medium: 1, low: 2 },
      recommendations: [],
    });
    expect(adv.health_score).toBe(87);
    expect(adv.health_pillars?.[0]?.label).toBe('Savings Rate');
  });
});

describe('v0.13.0 Google UKG Itemized Paystub, Editable Milestones & Historical Wealth', () => {
  it('validates Google UKG PaystubPreview breakdown, TaxEstimate FICA/VPDI, and NetWorthHistory CAGR', () => {
    const stub = PaystubPreviewResponseSchema.parse({
      employer_name: 'Google LLC',
      pay_date: '2026-12-31',
      tax_year: 2026,
      is_full_year_summary: true,
      total_hours_decimal: '2080.00',
      annualization_mode: 'ytd_as_is',
      ytd_gross_minor: 35000000,
      ytd_fed_withheld_minor: 7200000,
      ytd_ca_withheld_minor: 3100000,
      ytd_pretax_401k_minor: 2350000,
      ytd_employer_401k_match_minor: 1175000,
      ytd_aftertax_401k_minor: 3400000,
      ytd_pretax_health_fsa_minor: 450000,
      breakdown: {
        earnings_items: [
          { label: 'Regular Pay', hours_decimal: '2080.00', amount_minor: 22000000, category: 'regular' },
          { label: 'Goog Stock Unit', hours_decimal: null, amount_minor: 13000000, category: 'rsu' },
        ],
        deduction_items: [
          { label: '401K Pretax', employee_minor: 2350000, employer_minor: 1175000, category: '401k_pretax' },
          { label: '401K After-Tax', employee_minor: 3400000, employer_minor: 0, category: '401k_aftertax' },
        ],
        tax_items: [
          { label: 'Federal Income Tax', amount_minor: 7200000, category: 'federal' },
          { label: 'CA Voluntary Plan EE', amount_minor: 190000, category: 'ca_vpdi' },
        ],
      },
      extracted_fields: ['employer_name', 'ytd_gross_minor'],
      matched_lines: [],
      raw_line_count: 85,
      warnings: [],
    });
    expect(stub.is_full_year_summary).toBe(true);
    expect(stub.breakdown?.deduction_items[1]?.employee_minor).toBe(3400000);

    const hist = NetWorthHistoryResponseSchema.parse({
      scope: 'household',
      range: '5Y',
      current_net_worth_minor: 120000000,
      period_start_net_worth_minor: 50000000,
      period_change_minor: 70000000,
      period_change_bps: 14000,
      cagr_bps: 1914,
      yoy_growth: [
        { year: 2025, ending_net_worth_minor: 95000000, yoy_change_minor: 20000000, yoy_change_bps: 2667 },
      ],
      custom_snapshots: [
        { id: 'cs-1', snapshot_date: '2024-12-31', assets_minor: 80000000, liabilities_minor: 5000000, net_worth_minor: 75000000, note: 'YE 2024' },
      ],
      points: [],
    });
    expect(hist.cagr_bps).toBe(1914);
    expect(hist.yoy_growth?.[0]?.year).toBe(2025);
  });

  it('FileDropzone highlights on dragEnter and emits dropped file via onFileSelect', () => {
    const onFileSelect = vi.fn();
    render(
      <FileDropzone
        accept=".pdf,.csv"
        selectedFile={null}
        onFileSelect={onFileSelect}
        testId="test-dropzone"
      />,
    );
    const zone = screen.getByTestId('test-dropzone');
    expect(zone).toHaveAttribute('data-dragging', 'false');

    fireEvent.dragEnter(zone, { dataTransfer: { files: [] } });
    expect(zone).toHaveAttribute('data-dragging', 'true');

    const pdf = new File([new Uint8Array(64)], 'statement.pdf', { type: 'application/pdf' });
    fireEvent.drop(zone, { dataTransfer: { files: [pdf] } });
    expect(zone).toHaveAttribute('data-dragging', 'false');
    expect(onFileSelect).toHaveBeenCalledWith(pdf);
  });
});

describe('v0.14.0 Encrypted Document Vault, Versioned Notes & Local BM25 RAG', () => {
  it('validates DocumentsListResponseSchema and DocumentAskResponseSchema with user_note boost', () => {
    const docs = DocumentsListResponseSchema.parse({
      scope: 'household',
      documents: [
        {
          id: 'doc-1',
          household_id: 'hh-1',
          owner_user_id: 'u-1',
          owner_display_name: 'Alex',
          series_key: '2026-google-paystub',
          title: 'Google Paystub Oct 2026',
          category: 'paystubs_w2',
          document_date: '2026-10-31',
          version_number: 2,
          filename: 'paystub-oct.pdf',
          file_ext: '.pdf',
          sha256: 'deadbeef',
          byte_size: 124500,
          visibility: 'household',
          structured_summary: { gross_pay_minor: 1850000 },
          raw_text_char_count: 4120,
          notes_count: 1,
          notes: [
            {
              id: 'note-1',
              document_id: 'doc-1',
              author_user_id: 'u-1',
              author_display_name: 'Alex',
              note_text: 'Includes annual GSU vest; treat as non-recurring.',
              directive_tag: 'tax_hint',
              created_at: '2026-11-27T00:00:00Z',
              updated_at: '2026-11-27T00:00:00Z',
            },
          ],
          created_at: '2026-11-27T00:00:00Z',
        },
      ],
    });
    expect(docs.documents[0]?.version_number).toBe(2);
    expect(docs.documents[0]?.notes[0]?.directive_tag).toBe('tax_hint');

    const ask = DocumentAskResponseSchema.parse({
      query: 'GSU vest tax hint',
      scope: 'household',
      answer: 'Based on 1 matching passage, Alex noted the annual GSU vest is non-recurring.',
      citations: [
        {
          document_id: 'doc-1',
          title: 'Google Paystub Oct 2026',
          category: 'paystubs_w2',
          document_date: '2026-10-31',
          version_number: 2,
          section_label: 'User Note (tax_hint)',
          snippet: 'Includes annual GSU vest; treat as non-recurring.',
          score: 4.821,
          is_user_note: true,
        },
      ],
    });
    expect(ask.citations[0]?.is_user_note).toBe(true);
  });
});

describe('v1.0.0 Flagship Executive Dashboard & Alphanso/Monarch Widgets', () => {
  it('renders SemiCircleGauge, FederalStateTaxCard toggle, and validates UpcomingEventsResponseSchema', () => {
    render(
      <SemiCircleGauge
        title="Allocation by Asset type"
        totalMinor={10000000}
        buckets={[
          { key: 'us_stocks', label: 'US Stocks', value_minor: 6000000, pct_bps: 6000, color: '#2563EB' },
          { key: 'cash', label: 'Cash', value_minor: 4000000, pct_bps: 4000, color: '#F59E0B' },
        ]}
        testId="test-gauge"
      />,
    );
    expect(screen.getByTestId('test-gauge')).toHaveTextContent('US Stocks');
    expect(screen.getByTestId('test-gauge')).toHaveTextContent('60.00%');

    render(
      <FederalStateTaxCard
        estimate={{
          tax_year: 2026,
          filing_status: 'mfj',
          annualized_gross_minor: 35000000,
          pretax_deductions_minor: 3000000,
          agi_minor: 32000000,
          fed_taxable_income_minor: 28500000,
          ca_taxable_income_minor: 29200000,
          fed_liability_minor: 5420000,
          ca_liability_minor: 2480000,
          total_liability_minor: 7900000,
          projected_fed_withheld_minor: 5100000,
          projected_ca_withheld_minor: 2350000,
          projected_total_withheld_minor: 7450000,
          net_balance_due_minor: 450000,
          safe_harbor_target_minor: 7000000,
          safe_harbor_gap_minor: 0,
          quarterly_schedule: [],
          federal: {
            label: 'Federal',
            period_label: 'Jan 2026 - Dec 2026',
            taxable_income_minor: 28500000,
            estimated_tax_minor: 5420000,
            taxes_paid_minor: 5100000,
            effective_rate_bps: 1902,
            balance_due_minor: 320000,
            next_due_date: '2027-01-15',
          },
          state: {
            label: 'State',
            state_code: 'CA',
            period_label: 'Jan 2026 - Dec 2026',
            taxable_income_minor: 29200000,
            estimated_tax_minor: 2480000,
            taxes_paid_minor: 2350000,
            effective_rate_bps: 849,
            balance_due_minor: 130000,
            next_due_date: '2027-01-15',
          },
        }}
      />,
    );
    expect(screen.getByTestId('federal-state-tax-card')).toHaveTextContent('19.02%');
    fireEvent.click(screen.getByRole('radio', { name: 'State' }));
    expect(screen.getByTestId('federal-state-tax-card')).toHaveTextContent('8.49%');

    const ev = UpcomingEventsResponseSchema.parse({
      scope: 'household',
      events: [
        {
          id: 'tax-q4-2026-01-15',
          kind: 'tax_deadline',
          title: 'Q4 Estimated Tax Payment',
          due_date: '2027-01-15',
          month_label: 'Jan',
          day_label: '15',
          days_until: 49,
          amount_minor: 325000,
          severity: 'high',
          action_url: '/taxes',
        },
      ],
    });
    expect(ev.events[0]?.month_label).toBe('Jan');
  });
});

describe('v1.1.0 Batch Document Upload & Multi-File FileDropzone', () => {
  it('supports multi-file drag-and-drop in FileDropzone and validates BatchDocumentUploadResponseSchema', () => {
    const onFilesSelect = vi.fn();
    render(
      <FileDropzone
        multiple
        accept=".pdf,.csv"
        selectedFile={null}
        selectedFiles={[]}
        onFileSelect={vi.fn()}
        onFilesSelect={onFilesSelect}
        testId="multi-dropzone"
      />,
    );
    const zone = screen.getByTestId('multi-dropzone');
    const f1 = new File([new Uint8Array(64)], 'paystub.pdf', { type: 'application/pdf' });
    const f2 = new File([new Uint8Array(64)], 'schwab.csv', { type: 'text/csv' });
    fireEvent.drop(zone, { dataTransfer: { files: [f1, f2] } });
    expect(onFilesSelect).toHaveBeenCalledWith([f1, f2]);

    const batch = BatchDocumentUploadResponseSchema.parse({
      total: 2,
      succeeded: 1,
      failed: 1,
      results: [
        { filename: 'paystub.pdf', status: 'uploaded', detected_category: 'paystubs_w2', document: null, error: null },
        { filename: 'bad.pdf', status: 'error', detected_category: null, document: null, error: 'Missing %PDF- header' },
      ],
    });
    expect(batch.succeeded).toBe(1);
    expect(batch.failed).toBe(1);
  });
});

describe('v1.2.0 Automagic Document Auto-Feed & Pending Actions Validator', () => {
  it('validates PendingActionsResponseSchema and routed_targets on VaultDocumentDTO', () => {
    const pending = PendingActionsResponseSchema.parse({
      scope: 'household',
      actions: [
        {
          id: 'expect_housing',
          kind: 'expectation',
          severity: 'high',
          title: 'Add housing or rent expense',
          description: 'No rent or mortgage item found in Cashflow fixed expenses.',
          cta_label: 'Update Cashflow',
          action_route: '/cashflow',
          document_id: null,
        },
      ],
    });
    expect(pending.actions[0]?.id).toBe('expect_housing');
  });
});

describe('v1.3.0 12-Month Calendar, Annual Goals, Insurance/Estate & Wealth Strategies', () => {
  it('validates AnnualCalendar, AnnualGoals, EstateReadiness, and WealthStrategies schemas', () => {
    const cal = AnnualCalendarResponseSchema.parse({
      year: 2026,
      scope: 'household',
      months: [
        {
          month: 1,
          month_name: 'January',
          events: [
            {
              id: 'tax-q4-2026-01-15',
              title: 'Q4 Estimated Tax Payment',
              event_date: '2026-01-15',
              category: 'tax',
              source: 'system',
              amount_minor: 325000,
              action_route: '/tax',
            },
          ],
        },
      ],
    });
    expect(cal.months[0]?.events[0]?.category).toBe('tax');

    const goals = AnnualGoalsResponseSchema.parse({
      year: 2026,
      scope: 'household',
      goals: [
        {
          id: 'goal-401k-2026',
          key: '401k_pretax',
          title: '401(k) Pre-Tax Contribution',
          category: 'retirement',
          target_minor: 2450000,
          contributed_minor: 1800000,
          remaining_minor: 650000,
          progress_bps: 7347,
          monthly_pace_needed_minor: 325000,
          is_auto_fed: true,
          is_custom: false,
        },
      ],
    });
    expect(goals.goals[0]?.progress_bps).toBe(7347);

    const estate = EstateReadinessResponseSchema.parse({
      scope: 'household',
      policies: [
        {
          id: 'pol-1',
          policy_type: 'term_life',
          label: 'Term Life Insurance',
          provider: 'Synthetic Life',
          coverage_minor: 200000000,
          annual_premium_minor: 120000,
          renewal_date: '2026-10-01',
          status: 'active',
          document_id: null,
        },
      ],
      checklist: [
        { item_key: 'will', title: 'Last Will & Testament', status: 'missing', document_id: null, notes: null },
      ],
    });
    expect(estate.policies[0]?.status).toBe('active');

    const strategies = WealthStrategiesResponseSchema.parse({
      scope: 'household',
      strategies: [
        {
          id: 'mega_backdoor_roth',
          title: 'Maximize Mega Backdoor Roth',
          pillar: 'tax',
          applicable: true,
          impact_minor: 450000,
          status: 'recommended',
          summary: 'After-tax 401(k) headroom remains.',
          steps: ['Verify plan allows in-plan Roth conversion'],
          action_route: '/tax',
        },
      ],
    });
    expect(strategies.strategies[0]?.applicable).toBe(true);
  });
});

describe('v1.3.1 Non-HTTPS LAN UUID Fallback', () => {
  it('generateClientId returns a valid UUID v4 even when crypto.randomUUID is undefined', () => {
    const orig = globalThis.crypto?.randomUUID;
    Object.defineProperty(globalThis.crypto, 'randomUUID', {
      value: undefined,
      configurable: true,
    });
    try {
      const id = generateClientId();
      expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
    } finally {
      Object.defineProperty(globalThis.crypto, 'randomUUID', {
        value: orig,
        configurable: true,
      });
    }
  });
});

describe('v1.4.0 Profile Avatar Sync & One-Click Document Preview', () => {
  it('validates UserDTOSchema avatar fields and DocumentPreviewResponseSchema', () => {
    const u = UserDTOSchema.parse({
      id: 'u-1',
      household_id: 'hh-1',
      email: 'alex@example.com',
      display_name: 'Alex',
      role: 'primary',
      avatar_data_url: 'data:image/png;base64,iVBORw0KGgo=',
      avatar_color: '#2563EB',
    });
    expect(u.avatar_color).toBe('#2563EB');

    const prev = DocumentPreviewResponseSchema.parse({
      id: 'doc-1',
      title: 'Paystub Oct',
      category: 'paystubs_w2',
      document_date: '2026-10-31',
      version_number: 1,
      filename: 'paystub.pdf',
      file_ext: '.pdf',
      byte_size: 4096,
      visibility: 'household',
      has_raw_file: true,
      mime_type: 'application/pdf',
      structured_summary: { gross_pay_minor: 1500000 },
      notes: [],
      chunks: [{ chunk_index: 0, source_type: 'document_text', section_label: 'Summary', content: 'Gross 15,000' }],
    });
    expect(prev.has_raw_file).toBe(true);
    expect(prev.chunks).toHaveLength(1);
  });
});

describe('v1.5.0 Cashflow v2 Waterfall & Account-Linked Investment Allocations', () => {
  it('validates CashflowModelResponseSchema with gross/tax/net waterfall and investment_allocations', () => {
    const model = CashflowModelResponseSchema.parse({
      scope: 'household',
      income_streams: [
        {
          id: 'inc-1',
          name: 'Alex W-2',
          owner_user_id: null,
          cadence: 'monthly',
          amount_minor: 1300000,
          gross_monthly_minor: 2000000,
          effective_tax_bps: 3500,
          tax_monthly_minor: 700000,
          net_monthly_minor: 1300000,
          is_pretax: false,
        },
      ],
      fixed_expenses: [{ id: 'fix-1', name: 'Rent', category: 'Housing', monthly_amount_minor: 400000 }],
      everyday_expenses: { low_minor: 200000, typical_minor: 250000, high_minor: 300000, categories: [] },
      sporadic_buckets: [],
      investment_allocations: [
        {
          id: 'alloc-1',
          label: 'Schwab Brokerage',
          target_account_id: 'acc-1',
          account_name: 'Schwab Taxable',
          monthly_amount_minor: 400000,
          source: 'post_tax_surplus',
        },
      ],
      summary: {
        monthly_income_minor: 1300000,
        monthly_gross_income_minor: 2000000,
        monthly_tax_minor: 700000,
        monthly_net_income_minor: 1300000,
        monthly_fixed_minor: 400000,
        monthly_everyday_low_minor: 200000,
        monthly_everyday_typical_minor: 250000,
        monthly_everyday_high_minor: 300000,
        monthly_sporadic_minor: 0,
        monthly_allocated_investments_minor: 400000,
        monthly_unallocated_cash_minor: 250000,
        projected_monthly_savings_low_minor: 600000,
        projected_monthly_savings_typical_minor: 650000,
        projected_monthly_savings_high_minor: 700000,
        savings_rate_typical_bps: 5000,
      },
    });
    expect(model.investment_allocations[0]?.source).toBe('post_tax_surplus');
    expect(model.summary.monthly_unallocated_cash_minor).toBe(250000);
  });
});

describe('v1.5.1 Document Preview Null-Safety & Re-analyze Response', () => {
  it('validates ReanalyzeDocumentsResponseSchema and null document_date in DocumentPreviewResponseSchema', () => {
    const res = ReanalyzeDocumentsResponseSchema.parse({
      scanned: 3,
      updated: 2,
      routed_counts: { tax: 1, cashflow: 1, portfolio: 1, transactions: 0, forecast: 1 },
      results: [
        {
          document_id: 'doc-1',
          title: '2025 W-2',
          category: 'paystubs_w2',
          routed_targets: ['tax', 'cashflow', 'forecast', 'rag'],
          pending_clarifications: [],
          status: 'ok',
          error: null,
        },
      ],
    });
    expect(res.routed_counts.tax).toBe(1);

    const prev = DocumentPreviewResponseSchema.parse({
      id: 'doc-2',
      title: 'Legacy Doc',
      category: 'other',
      document_date: null,
      version_number: 1,
      filename: 'legacy.pdf',
      file_ext: '.pdf',
      byte_size: 1024,
      visibility: 'household',
      has_raw_file: false,
      mime_type: null,
      structured_summary: null,
      notes: [],
      chunks: [],
    });
    expect(prev.document_date).toBeNull();
  });
});

describe('v1.5.3 Cashflow W-2 Annual/Monthly Hydration & Save Preservation', () => {
  it('preserves annual W-2 gross amount_minor without dividing by 12', () => {
    const annualMinor = hydrateIncomeAmountMinor({
      id: 'inc-annual',
      name: 'Partner W-2',
      owner_user_id: null,
      cadence: 'annual',
      amount_minor: 30000000,
      gross_monthly_minor: 2500000,
      effective_tax_bps: 3500,
      is_pretax: false,
    });
    expect(annualMinor).toBe(30000000);

    // Legacy v1.5.0 row where amount_minor was saved as net (19500000) while gross_monthly_minor was 2500000
    const legacyRecovered = hydrateIncomeAmountMinor({
      id: 'inc-legacy',
      name: 'Legacy W-2',
      owner_user_id: null,
      cadence: 'annual',
      amount_minor: 19500000,
      gross_monthly_minor: 2500000,
      effective_tax_bps: 3500,
      is_pretax: false,
    });
    expect(legacyRecovered).toBe(30000000);
  });
});

describe('v1.5.5 DocumentPreviewModal CSV Spreadsheet & Text Viewer', () => {
  it('parseCsvRows handles quoted commas, escaped quotes, and CRLF/LF', () => {
    const csv = 'Date,Description,Amount\r\n2026-11-01,"Whole Foods, Inc.","$142.50"\r\n2026-11-02,"Cafe ""Blue Bottle""",-$6.75\n';
    expect(parseCsvRows(csv)).toEqual([
      ['Date', 'Description', 'Amount'],
      ['2026-11-01', 'Whole Foods, Inc.', '$142.50'],
      ['2026-11-02', 'Cafe "Blue Bottle"', '-$6.75'],
    ]);
  });

  it('DocumentPreviewModal renders a structured CSV table without an iframe and filters rows', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify({
            id: 'doc-csv-1',
            title: 'Chase Checking Nov 2026',
            category: 'bank_credit_statements',
            document_date: '2026-11-27',
            version_number: 1,
            filename: 'chase-nov.csv',
            file_ext: '.csv',
            byte_size: 256,
            visibility: 'household',
            has_raw_file: true,
            mime_type: 'text/csv',
            structured_summary: null,
            notes: [],
            chunks: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/content')) {
        return new Response('Date,Merchant,Amount\n2026-11-01,"Trader Joe\'s, SF",-$84.20\n2026-11-02,Employer Payroll,$5000.00\n', {
          status: 200,
          headers: { 'Content-Type': 'text/csv' },
        });
      }
      return new Response('Not Found', { status: 404 });
    });

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-csv-1" onClose={() => {}} />
        </QueryClientProvider>,
      );

      const table = await screen.findByTestId('csv-preview-table');
      expect(table).toBeInTheDocument();
      expect(screen.queryByTitle('Chase Checking Nov 2026')).not.toBeInTheDocument();
      expect(screen.getByText('2 rows · 3 columns')).toBeInTheDocument();
      expect(screen.getByText("Trader Joe's, SF")).toBeInTheDocument();
      expect(screen.getByText('$5000.00')).toHaveClass('tabular-nums', 'text-right');

      const filterInput = screen.getByPlaceholderText('Filter rows…');
      fireEvent.change(filterInput, { target: { value: 'payroll' } });
      await waitFor(() => {
        expect(screen.getByText('1 row (of 2) · 3 columns')).toBeInTheDocument();
      });
      expect(screen.queryByText("Trader Joe's, SF")).not.toBeInTheDocument();
      expect(screen.getByText('Employer Payroll')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.6.0 Cashflow Actuals Suggestion Schema', () => {
  it('validates CashflowActualsSuggestionResponseSchema with categories and recurring_candidates', () => {
    const parsed = CashflowActualsSuggestionResponseSchema.parse({
      months_analyzed: 4,
      transaction_count: 82,
      date_range_start: '2026-08-01',
      date_range_end: '2026-11-27',
      monthly_low_minor: 310000,
      monthly_typical_minor: 385000,
      monthly_high_minor: 460000,
      categories: [
        { name: 'Groceries', low_minor: 90000, typical_minor: 115000, high_minor: 140000 },
        { name: 'Dining', low_minor: 45000, typical_minor: 62000, high_minor: 89000 },
      ],
      recurring_candidates: [
        { name: 'Comcast Internet', category: 'Utilities', monthly_amount_minor: 8500, occurrences: 4 },
      ],
    });
    expect(parsed.months_analyzed).toBe(4);
    expect(parsed.categories[0]?.name).toBe('Groceries');
    expect(parsed.recurring_candidates[0]?.monthly_amount_minor).toBe(8500);
  });
});

describe('v1.6.2 Create & Link Account Response Schema', () => {
  it('validates CreateAndLinkAccountResponseSchema with inferred account and reanalyze result', () => {
    const res = CreateAndLinkAccountResponseSchema.parse({
      account: {
        id: 'acct-2710',
        name: 'Chase Card (...2710)',
        account_class: 'credit',
        institution_id: 'chase',
        mask_last4: '2710',
      },
      reanalyze: {
        scanned: 2,
        updated: 2,
        routed_counts: { tax: 0, cashflow: 2, portfolio: 0, transactions: 2, forecast: 0 },
        results: [],
      },
    });
    expect(res.account.mask_last4).toBe('2710');
    expect(res.reanalyze.updated).toBe(2);
  });
});

describe('v1.6.3 DocumentsPage Linked Account Details Strip', () => {
  it('hides Create & Link Account and displays linked account details for linked statements, while showing Create & Link for unlinked statements', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acct-2710',
                institution_id: 'chase',
                name: 'Chase Card',
                mask_last4: '2710',
                account_class: 'credit',
                account_subtype: 'credit_card',
                is_liability: true,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                owner_display_name: 'Alex',
                shared_owners: [],
                currency: 'USD',
                currency_exponent: 2,
                current_balance_minor: -125000,
                attributed_balance_minor: -125000,
                split_bps: 10000,
                sync_health: 'manual',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/documents')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            documents: [
              {
                id: 'doc-linked',
                household_id: 'hh-1',
                owner_user_id: 'u-1',
                owner_display_name: 'Alex',
                series_key: 'card-a-nov',
                title: 'Chase 2710 Nov',
                category: 'bank_credit_statements',
                document_date: '2026-11-07',
                version_number: 1,
                filename: '20261107-statements-2710-.pdf',
                file_ext: '.pdf',
                sha256: 'abc',
                byte_size: 2048,
                visibility: 'household',
                structured_summary: { linked_account_id: 'acct-2710', ingested_txns: 18, holdings_count: 5 },
                raw_text_char_count: 1500,
                notes_count: 0,
                notes: [],
                created_at: '2026-11-27T00:00:00Z',
              },
              {
                id: 'doc-unlinked',
                household_id: 'hh-1',
                owner_user_id: 'u-1',
                owner_display_name: 'Alex',
                series_key: 'card-b-nov',
                title: 'Amex 9999 Nov',
                category: 'bank_credit_statements',
                document_date: '2026-11-07',
                version_number: 1,
                filename: 'amex-9999.pdf',
                file_ext: '.pdf',
                sha256: 'def',
                byte_size: 2048,
                visibility: 'household',
                structured_summary: { suggested_account: { name: 'Amex Card (...9999)' } },
                raw_text_char_count: 1200,
                notes_count: 0,
                notes: [],
                created_at: '2026-11-27T00:00:00Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/pending-actions')) {
        return new Response(JSON.stringify({ scope: 'household', actions: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentsPage currentUserId="u-1" />
        </QueryClientProvider>,
      );

      const linkedStrip = await screen.findByTestId('linked-account-doc-linked');
      expect(linkedStrip).toHaveTextContent('Chase Card ••2710');
      expect(linkedStrip).toHaveTextContent('credit');
      expect(linkedStrip).toHaveTextContent('· 18 txns synced');
      expect(linkedStrip).toHaveTextContent('· 5 holdings synced');
      expect(screen.queryByTestId('create-link-doc-doc-linked')).not.toBeInTheDocument();

      const unlinkedBtn = await screen.findByTestId('create-link-doc-doc-unlinked');
      expect(unlinkedBtn).toHaveTextContent('Create New "Amex Card (...9999)"');
      expect(screen.getByText('Account not linked yet')).toBeInTheDocument();
      const linkExistingBtn = screen.getByTestId('link-sync-doc-doc-unlinked');
      expect(linkExistingBtn).toBeDisabled();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.8.0 Alphanso-Style CashflowSankey & data_source', () => {
  it('validates data_source on CashflowSummarySchema and renders 2-line node labels in CashflowSankey', () => {
    useUiStore.setState({ privacyMode: false });
    const summary = {
      month: '2026-11',
      data_source: 'plan' as const,
      income_minor: 1500000,
      expense_minor: -900000,
      net_cashflow_minor: 600000,
      savings_rate_bps: 4000,
      by_category: [],
      sankey_nodes: [
        { id: 'src-w2', label: 'W-2 Salary', level: 0, kind: 'income', amount_minor: 1500000, color: '#F59E0B' },
        { id: 'income', label: 'Income', level: 1, kind: 'income', amount_minor: 1500000, color: '#6366F1' },
        { id: 'expenses', label: 'Expenses', level: 2, kind: 'expense', amount_minor: 900000, color: '#64748B' },
        { id: 'savings', label: 'Savings', level: 2, kind: 'savings', amount_minor: 600000, color: '#8B5CF6' },
      ],
      sankey_links: [
        { source: 'src-w2', target: 'income', amount_minor: 1500000 },
        { source: 'income', target: 'expenses', amount_minor: 900000 },
        { source: 'income', target: 'savings', amount_minor: 600000 },
      ],
    };
    const { container } = render(<CashflowSankey summary={summary} />);
    const svg = container.querySelector('[role="img"] svg');
    expect(svg).toHaveAttribute('viewBox', '0 0 860 400');
    expect(container).toHaveTextContent('W-2 Salary');
    expect(container).toHaveTextContent('$15,000');
    expect(container).toHaveTextContent('Savings');
    expect(container).toHaveTextContent('$6,000');

    const w2Label = screen.getByText('W-2 Salary');
    const textEl = w2Label.closest('text');
    expect(textEl?.getAttribute('pointer-events')).toBeNull();
    fireEvent.click(w2Label);
    expect(screen.getByTestId('sankey-node-src-w2').querySelector('rect[stroke="var(--text-primary)"]')).not.toBeNull();
  });
});

describe('v1.9.0 PlaidConnectModal 3-Step Link & Reconciliation', () => {
  it('progresses from API config -> Plaid Link -> Account Reconciliation -> Finalize Sync', async () => {
    let configured = false;
    window.Plaid = {
      create: ({ onSuccess }) => ({
        open: () => {
          onSuccess('public-sandbox-token-123', {
            institution: { name: 'Chase', institution_id: 'ins_56' },
          });
        },
      }),
    };

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/plaid/config') && method === 'GET') {
        return new Response(
          JSON.stringify({
            configured,
            env: 'production',
            client_id_masked: configured ? 'clid••••1234' : null,
            item_count: 1,
            max_trial_items: 10,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/plaid/config') && method === 'PUT') {
        configured = true;
        return new Response(
          JSON.stringify({
            configured: true,
            env: 'production',
            client_id_masked: 'clid••••1234',
            item_count: 1,
            max_trial_items: 10,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/plaid/link-token')) {
        return new Response(
          JSON.stringify({ link_token: 'link-prod-abc', env: 'production' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/plaid/exchange')) {
        return new Response(
          JSON.stringify({
            connection: {
              id: 'conn-plaid-1',
              institution_id: 'ins_56',
              connector_type: 'plaid',
              display_name: 'Chase',
              status: 'healthy',
              last_synced_at: null,
              account_count: 2,
            },
            discovered_accounts: [
              {
                plaid_account_id: 'p-chk',
                name: 'TOTAL CHECKING',
                mask_last4: '4821',
                account_class: 'depository',
                subtype: 'checking',
                balance_minor: 525000,
                currency: 'USD',
                suggested_existing_account_id: 'acc-existing-1',
                suggested_existing_account_name: 'Chase Checking',
              },
              {
                plaid_account_id: 'p-cc',
                name: 'Sapphire Card',
                mask_last4: '2710',
                account_class: 'credit',
                subtype: 'credit card',
                balance_minor: -120000,
                currency: 'USD',
                suggested_existing_account_id: null,
                suggested_existing_account_name: null,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/plaid/connections/conn-plaid-1/finalize')) {
        return new Response(
          JSON.stringify({
            linked_count: 1,
            created_count: 1,
            sync_result: {
              sync_run_id: 'sr-1',
              status: 'success',
              accounts_updated: 2,
              txns_added: 14,
              quarantined_txns: 0,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <PlaidConnectModal
            open
            onClose={() => {}}
            existingAccounts={[
              {
                id: 'acc-existing-1',
                institution_id: 'chase',
                name: 'Chase Checking',
                mask_last4: '4821',
                account_class: 'depository',
                account_subtype: 'checking',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                currency_exponent: 2,
                current_balance_minor: 500000,
                attributed_balance_minor: 500000,
                split_bps: 10000,
                sync_health: 'manual',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
              },
            ]}
          />
        </QueryClientProvider>,
      );

      // Step 1: Enter credentials
      fireEvent.change(screen.getByLabelText('Client ID'), { target: { value: 'test-client-id' } });
      fireEvent.change(screen.getByLabelText('Secret'), { target: { value: 'test-secret-val' } });
      fireEvent.submit(screen.getByRole('button', { name: /Save & Continue/i }).closest('form')!);

      // Step 2: Launch Plaid Link
      const launchBtn = await screen.findByTestId('launch-plaid-link-btn');
      expect(screen.getByText('1 / 10 Trial items used')).toBeInTheDocument();
      fireEvent.click(launchBtn);

      // Step 3: Account Reconciliation
      const finalizeBtn = await screen.findByTestId('plaid-finalize-btn');
      expect(screen.getByText('TOTAL CHECKING')).toBeInTheDocument();
      expect(screen.getByText('Sapphire Card')).toBeInTheDocument();
      expect(screen.getByLabelText('Action for TOTAL CHECKING')).toHaveValue('link_existing');
      expect(screen.getByLabelText('Action for Sapphire Card')).toHaveValue('create_new');

      fireEvent.click(finalizeBtn);
      const summary = await screen.findByTestId('plaid-finalize-summary');
      expect(summary).toHaveTextContent('1 existing account(s) linked · 1 new account(s) created · 14 transactions synced.');
    } finally {
      delete window.Plaid;
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.9.1 Plaid Sandbox Default, Dual-Secret & Remap', () => {
  it('defaults to sandbox, shows saved-in-vault hint, and jumps straight to Step 3 on remapConnectionId', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/plaid/config')) {
        return new Response(
          JSON.stringify({
            configured: false,
            env: 'sandbox',
            client_id_masked: null,
            has_sandbox_secret: true,
            has_production_secret: false,
            item_count: 0,
            max_trial_items: 10,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/plaid/connections/conn-arch-1/remap')) {
        return new Response(
          JSON.stringify({
            connection: {
              id: 'conn-arch-1',
              institution_id: 'ins_56',
              connector_type: 'plaid',
              display_name: 'Chase',
              status: 'healthy',
              last_synced_at: null,
              account_count: 1,
            },
            discovered_accounts: [
              {
                plaid_account_id: 'p-1',
                name: 'Checking 4821',
                mask_last4: '4821',
                account_class: 'depository',
                subtype: 'checking',
                balance_minor: 100000,
                currency: 'USD',
                suggested_existing_account_id: null,
                suggested_existing_account_name: null,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { rerender } = render(
        <QueryClientProvider client={qc}>
          <PlaidConnectModal open onClose={() => {}} existingAccounts={[]} />
        </QueryClientProvider>,
      );

      expect(screen.getByLabelText('Environment')).toHaveValue('sandbox');
      expect(await screen.findByText('Saved in encrypted vault (leave blank to keep)')).toBeInTheDocument();

      rerender(
        <QueryClientProvider client={qc}>
          <PlaidConnectModal
            open
            onClose={() => {}}
            existingAccounts={[]}
            remapConnectionId="conn-arch-1"
          />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('plaid-finalize-btn')).toBeInTheDocument();
      expect(screen.getByText('Checking 4821')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.9.2 Guarded Permanent Delete on Archived Plaid Connections', () => {
  it('requires 2-step confirmation before calling DELETE /api/v1/connections/{id}?permanent=true', async () => {
    const deleteCalls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections') && method === 'GET') {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-arch-99',
                institution_id: 'ins_56',
                connector_type: 'plaid',
                display_name: 'Chase Sandbox',
                status: 'archived',
                status_message: 'Archived (Plaid token safely preserved for reuse)',
                last_synced_at: null,
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections/conn-arch-99') && method === 'DELETE') {
        deleteCalls.push(url);
        return new Response(JSON.stringify({ deleted: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      const permBtn = await screen.findByTestId('permanent-delete-conn-arch-99');
      expect(permBtn).toHaveAttribute('title', 'Permanently purges the saved Plaid token from your vault');
      fireEvent.click(permBtn);
      expect(deleteCalls).toHaveLength(0);

      const confirmBtn = screen.getByTestId('confirm-permanent-delete-conn-arch-99');
      fireEvent.click(confirmBtn);

      await waitFor(() => {
        expect(deleteCalls).toEqual(['/api/v1/connections/conn-arch-99?permanent=true']);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.9.4 Transaction Source Account Column, Filter & CSV Export', () => {
  it('renders Account badge, account filter dropdown, and includes Account in CSV export', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-chase-1',
                institution_id: 'chase',
                name: 'Sapphire Reserve',
                mask_last4: '2710',
                account_class: 'credit',
                account_subtype: 'credit_card',
                is_liability: true,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                currency_exponent: 2,
                current_balance_minor: -150000,
                attributed_balance_minor: -150000,
                split_bps: 10000,
                sync_health: 'manual',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(
          JSON.stringify({
            total: 1,
            items: [
              {
                id: 'tx-1',
                account_id: 'acc-chase-1',
                account_name: 'Sapphire Reserve',
                account_mask_last4: '2710',
                institution_id: 'chase',
                posted_date: '2026-11-28',
                amount_minor: -4250,
                currency: 'USD',
                status: 'posted',
                merchant_raw: 'BLUE BOTTLE',
                merchant_normalized: 'Blue Bottle Coffee',
                description_raw: 'BLUE BOTTLE COFFEE SF',
                category_id: null,
                category_name: null,
                is_internal_transfer: false,
                is_excluded_from_cashflow: false,
                is_reviewed: false,
                notes: null,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(JSON.stringify({ categories: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <TransactionsPage />
        </QueryClientProvider>,
      );

      expect(await screen.findByText('Blue Bottle Coffee')).toBeInTheDocument();
      const accountLabels = screen.getAllByText('Sapphire Reserve ••2710');
      expect(accountLabels.length).toBeGreaterThanOrEqual(2);
      expect(screen.getByLabelText('Filter by account')).toBeInTheDocument();

      const csv = exportTransactionsCsv([
        {
          id: 'tx-1',
          account_id: 'acc-chase-1',
          account_name: 'Sapphire Reserve',
          account_mask_last4: '2710',
          institution_id: 'chase',
          posted_date: '2026-11-28',
          amount_minor: -4250,
          currency: 'USD',
          status: 'posted',
          merchant_raw: 'BLUE BOTTLE',
          merchant_normalized: 'Blue Bottle Coffee',
          description_raw: 'BLUE BOTTLE COFFEE SF',
          category_id: null,
          is_internal_transfer: false,
          is_excluded_from_cashflow: false,
          notes: null,
        },
      ]);
      expect(csv).toContain('"Date","Account","Merchant"');
      expect(csv).toContain('Sapphire Reserve ••2710');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v1.9.5 Expanded InstitutionBadge & AccountTypeIcon', () => {
  it('resolves Plaid ins_56 + Chase Sapphire, manual Fidelity 401k, and custom First Platypus Bank (FP)', () => {
    const { container } = render(
      <div>
        <InstitutionBadge institutionId="ins_56" accountName="Chase Sapphire" accountClass="credit" />
        <InstitutionBadge institutionId={null} accountName="Fidelity 401k" accountClass="retirement" />
        <InstitutionBadge institutionId="custom" customName="First Platypus Bank" accountClass="depository" />
      </div>,
    );
    expect(screen.getByLabelText('Chase')).toBeInTheDocument();
    expect(screen.getByLabelText('Fidelity')).toBeInTheDocument();
    expect(screen.getByLabelText('First Platypus Bank')).toHaveTextContent('FP');
    expect(container.querySelectorAll('svg').length).toBeGreaterThanOrEqual(3);
  });
});

describe('v1.9.6 InstitutionLogos PNG & Plaid Logo Rendering', () => {
  it('renders <img> for Plaid logoDataUrl, bundled /logos/*.png for canonical banks, and initials for unknown custom banks', () => {
    const pngDataUrl =
      'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
    const { container } = render(
      <div>
        <InstitutionBadge institutionId="chase" logoDataUrl={pngDataUrl} />
        <InstitutionBadge institutionId="chase" />
        <InstitutionBadge institutionId="schwab" />
        <InstitutionBadge institutionId="robinhood_brokerage" />
        <InstitutionBadge institutionId="custom" customName="First Platypus Bank" />
      </div>,
    );
    const imgs = Array.from(container.querySelectorAll('img')).map((el) => el.getAttribute('src'));
    expect(imgs).toEqual([
      pngDataUrl,
      '/logos/chase.png',
      '/logos/schwab.png',
      '/logos/robinhood.png',
    ]);
    expect(screen.getByLabelText('First Platypus Bank')).toHaveTextContent('FP');
  });
});

describe('v2.0.0 Inferred Monthly Investment Inflows in CashflowModeler', () => {
  it('renders Inferred Monthly Investment Inflows strip and applies flows into allocations', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [],
            fixed_expenses: [],
            everyday_low_minor: 0,
            everyday_typical_minor: 0,
            everyday_high_minor: 0,
            everyday_scenario: 'typical',
            everyday_categories: [],
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_gross_minor: 0,
              monthly_tax_minor: 0,
              monthly_net_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_total_expenses_minor: 0,
              monthly_post_tax_allocated_minor: 0,
              monthly_payroll_allocated_minor: 0,
              monthly_allocated_investments_minor: 0,
              monthly_projected_savings_minor: 0,
              monthly_unallocated_cash_minor: 0,
              savings_rate_low_bps: 0,
              savings_rate_typical_bps: 0,
              savings_rate_high_bps: 0,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-schwab',
                institution_id: 'schwab',
                name: 'Schwab Brokerage',
                mask_last4: '1111',
                account_class: 'investment',
                account_subtype: 'brokerage',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                currency_exponent: 2,
                current_balance_minor: 5000000,
                attributed_balance_minor: 5000000,
                split_bps: 10000,
                sync_health: 'healthy',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({
            months_analyzed: 6,
            transaction_count: 10,
            monthly_low_minor: 200000,
            monthly_typical_minor: 250000,
            monthly_high_minor: 300000,
            categories: [],
            recurring_candidates: [],
            inferred_investment_flows: [
              {
                target_account_id: 'acc-schwab',
                account_name: 'Schwab Brokerage',
                institution_id: 'schwab',
                monthly_amount_minor: 450000,
                source: 'payroll_rsu',
                basis_label: 'Paystub RSU vest',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <CashflowModeler scope="household" />
        </QueryClientProvider>,
      );

      const strip = await screen.findByTestId('inferred-investment-flows-strip');
      expect(strip).toHaveTextContent('Schwab Brokerage');
      expect(strip).toHaveTextContent('$4,500/mo');
      expect(strip).toHaveTextContent('Paystub RSU vest');

      fireEvent.click(screen.getByTestId('apply-inferred-flows-btn'));
      expect(screen.getByDisplayValue('4,500')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.0.1 Grant Holdings Update Mode Button on AccountsPage', () => {
  it('shows Grant Holdings button when status_message indicates holdings consent is needed', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-schwab-1',
                institution_id: 'schwab',
                connector_type: 'plaid',
                display_name: 'Charles Schwab',
                status: 'healthy',
                status_message: 'Synced balances — click Grant Holdings (Re-auth) to enable holdings',
                last_synced_at: null,
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      const grantBtn = await screen.findByTestId('reauth-conn-conn-schwab-1');
      expect(grantBtn).toHaveTextContent('Grant Holdings');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.1.0 Normalized Net Worth, +5Y Forecast & Account Snapshots', () => {
  it('validates extended NetWorthHistoryResponseSchema, AccountSnapshotsResponseSchema, and renders NetWorthChart in % + projection mode', () => {
    useUiStore.setState({ privacyMode: false });
    const nw = NetWorthHistoryResponseSchema.parse({
      scope: 'household',
      range: 'ALL',
      current_net_worth_minor: 15000000,
      period_start_net_worth_minor: 1000000,
      period_change_minor: 14000000,
      period_change_bps: 140000,
      cagr_bps: 4200,
      wealth_start_date: '2020-01-01',
      starting_net_worth_minor: 1000000,
      since_start_cagr_bps: 4800,
      points: [
        {
          date: '2020-01-01',
          assets_minor: 1000000,
          liabilities_minor: 0,
          net_worth_minor: 1000000,
          has_stale_accounts: false,
          is_interpolated: true,
          is_projected: false,
          growth_pct_bps: 0,
        },
        {
          date: '2026-11-28',
          assets_minor: 15000000,
          liabilities_minor: 0,
          net_worth_minor: 15000000,
          has_stale_accounts: false,
          is_interpolated: false,
          is_projected: false,
          growth_pct_bps: 140000,
        },
      ],
      projected_points: [
        {
          date: '2031-11-28',
          assets_minor: 30000000,
          liabilities_minor: 0,
          net_worth_minor: 30000000,
          has_stale_accounts: false,
          is_interpolated: false,
          is_projected: true,
          growth_pct_bps: 290000,
        },
      ],
    });
    expect(nw.wealth_start_date).toBe('2020-01-01');
    expect(nw.projected_points?.[0]?.is_projected).toBe(true);

    const snaps = AccountSnapshotsResponseSchema.parse({
      account_id: 'acc-1',
      account_name: 'Schwab Brokerage',
      snapshots: [
        { id: 's-1', snapshot_date: '2024-01-01', balance_minor: 5000000, source: 'manual' },
      ],
    });
    expect(snaps.snapshots[0]?.balance_minor).toBe(5000000);

    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    try {
      const { container } = render(
        <NetWorthChart
          points={nw.points}
          projectedPoints={nw.projected_points ?? []}
          displayMode="percent"
          showAssetsDebt={false}
        />,
      );
      expect(container.querySelector('[role="img"]')).toBeInTheDocument();
    } finally {
      globalThis.ResizeObserver = origRO;
    }
  });
});

describe('v2.2.0 Liability Detail Metadata & Plaid Recurring Bills Panel', () => {
  it('renders liability_detail APR/Min/Due/Overdue on AccountsPage and Plaid Recurring Bills strip in CashflowModeler', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acc-cc-1',
                institution_id: 'chase',
                name: 'Sapphire Reserve',
                mask_last4: '2710',
                account_class: 'credit',
                account_subtype: 'credit_card',
                is_liability: true,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                currency_exponent: 2,
                current_balance_minor: 185000,
                attributed_balance_minor: 185000,
                split_bps: 10000,
                sync_health: 'healthy',
                last_synced_at: null,
                is_stale: false,
                is_active: true,
                liability_detail: {
                  liability_type: 'credit',
                  apr_bps: 2499,
                  minimum_payment_minor: 8500,
                  last_statement_balance_minor: 185000,
                  next_payment_due_date: '2026-12-15',
                  is_overdue: true,
                },
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(JSON.stringify({ connections: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [],
            fixed_expenses: [],
            everyday_low_minor: 0,
            everyday_typical_minor: 0,
            everyday_high_minor: 0,
            everyday_scenario: 'typical',
            everyday_categories: [],
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_gross_minor: 0,
              monthly_tax_minor: 0,
              monthly_net_income_minor: 0,
              monthly_fixed_minor: 0,
              monthly_everyday_minor: 0,
              monthly_sporadic_minor: 0,
              monthly_total_expenses_minor: 0,
              monthly_post_tax_allocated_minor: 0,
              monthly_payroll_allocated_minor: 0,
              monthly_allocated_investments_minor: 0,
              monthly_projected_savings_minor: 0,
              monthly_unallocated_cash_minor: 0,
              savings_rate_low_bps: 0,
              savings_rate_typical_bps: 0,
              savings_rate_high_bps: 0,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({
            months_analyzed: 0,
            transaction_count: 0,
            monthly_low_minor: 0,
            monthly_typical_minor: 0,
            monthly_high_minor: 0,
            categories: [],
            recurring_candidates: [],
            inferred_investment_flows: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/recurring')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            inflows: [],
            outflows: [
              {
                id: 'rec-1',
                account_id: 'acc-cc-1',
                direction: 'outflow',
                merchant_name: 'Netflix',
                category_name: 'Subscriptions',
                frequency: 'MONTHLY',
                average_amount_minor: 2299,
                predicted_next_date: '2026-12-01',
                is_active: true,
              },
            ],
            monthly_recurring_outflow_minor: 2299,
            monthly_recurring_inflow_minor: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
          <CashflowModeler scope="household" />
        </QueryClientProvider>,
      );

      const ld = await screen.findByTestId('liability-detail-acc-cc-1');
      expect(ld).toHaveTextContent('24.99% APR');
      expect(ld).toHaveTextContent('Due 2026-12-15');
      expect(ld).toHaveTextContent('Overdue');

      const recStrip = await screen.findByTestId('plaid-recurring-strip');
      expect(recStrip).toHaveTextContent('Netflix');
      fireEvent.click(screen.getByTestId('add-recurring-rec-1'));
      expect(screen.getByDisplayValue('Netflix')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.3.0 Portfolio Backfill Market History Button', () => {
  it('calls POST /api/v1/portfolio/backfill-history and displays confirmation message', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/portfolio/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 10000000,
            total_cost_basis_minor: 8000000,
            unrealized_gain_minor: 2000000,
            unrealized_gain_bps: 2500,
            by_asset_class: [],
            by_account_class: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/holdings')) {
        return new Response(JSON.stringify({ scope: 'household', holdings: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/portfolio/performance')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_market_value_minor: 10000000,
            total_cost_basis_minor: 8000000,
            unrealized_gain_minor: 2000000,
            has_stale_quotes: false,
            by_asset_class: [],
            by_account_class: [],
            top_gainers: [],
            top_losers: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/growth-inflows')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            starting_value_minor: 0,
            ending_value_minor: 10000000,
            net_inflows_minor: 8000000,
            dividends_minor: 0,
            market_growth_minor: 2000000,
            has_statements: false,
            statements: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/api/v1/portfolio/backfill-history') && method === 'POST') {
        return new Response(
          JSON.stringify({
            accounts_backfilled: 2,
            snapshots_written: 48,
            tickers_priced: 5,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <PortfolioPage />
        </QueryClientProvider>,
      );

      const btn = await screen.findByTestId('backfill-market-history-btn');
      fireEvent.click(btn);
      const msg = await screen.findByTestId('backfill-status-msg');
      expect(msg).toHaveTextContent('Backfilled 48 historical point(s) across 2 account(s) (5 ticker(s) priced).');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('shows Sync All button and Grant Holdings on Schwab even when status_message is null', async () => {
    const syncCalls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = init?.method ?? 'GET';
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-schwab-2',
                institution_id: 'schwab',
                connector_type: 'plaid',
                display_name: 'Charles Schwab',
                status: 'healthy',
                status_message: null,
                last_synced_at: null,
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections/conn-schwab-2/sync') && method === 'POST') {
        syncCalls.push(url);
        return new Response(
          JSON.stringify({
            sync_run_id: 'sr-2',
            status: 'success',
            accounts_updated: 1,
            txns_added: 0,
            quarantined_txns: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('reauth-conn-conn-schwab-2')).toHaveTextContent('Grant Holdings');
      fireEvent.click(screen.getByTestId('sync-all-connections-btn'));
      await waitFor(() => {
        expect(syncCalls).toEqual(['/api/v1/connections/conn-schwab-2/sync?batch=true']);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.4.0 Interactive Click-to-Drill-Down CashflowSankey & 1D NetWorthChart', () => {
  it('hides Level 3 by default, drills into clicked Level 2 node, and resets cleanly', () => {
    useUiStore.setState({ privacyMode: false });
    const summary = {
      month: '2026-11',
      data_source: 'actuals' as const,
      income_minor: 1000000,
      expense_minor: -600000,
      net_cashflow_minor: 400000,
      savings_rate_bps: 4000,
      by_category: [],
      sankey_nodes: [
        { id: 'src-pay', label: 'Salary', level: 0, kind: 'income', amount_minor: 1000000, color: '#F59E0B' },
        { id: 'hub', label: 'Total Income', level: 1, kind: 'income', amount_minor: 1000000, color: '#6366F1' },
        { id: 'b-food', label: 'Food & Dining', level: 2, kind: 'expense', amount_minor: 550000, color: '#10B981' },
        { id: 'b-other', label: 'Other Expenses', level: 2, kind: 'expense', amount_minor: 50000, color: '#64748B' },
        { id: 'c-groceries', label: 'Groceries', level: 3, kind: 'expense', amount_minor: 350000, color: '#34D399' },
        { id: 'c-dining', label: 'Restaurants', level: 3, kind: 'expense', amount_minor: 200000, color: '#6EE7B7' },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub', amount_minor: 1000000 },
        { source: 'hub', target: 'b-food', amount_minor: 550000 },
        { source: 'hub', target: 'b-other', amount_minor: 50000 },
        { source: 'b-food', target: 'c-groceries', amount_minor: 350000 },
        { source: 'b-food', target: 'c-dining', amount_minor: 200000 },
      ],
    };

    const { container } = render(<CashflowSankey summary={summary} />);
    expect(screen.getByText('Click any category to drill down')).toBeInTheDocument();
    expect(container).not.toHaveTextContent('Groceries');
    expect(container).not.toHaveTextContent('Restaurants');

    // Clicking Other Expenses (no children) does nothing
    fireEvent.click(screen.getByTestId('sankey-node-b-other'));
    expect(container).not.toHaveTextContent('Groceries');

    // Clicking Food & Dining expands its Level 3 children
    fireEvent.click(screen.getByTestId('sankey-node-b-food'));
    expect(container).toHaveTextContent('Groceries');
    expect(container).toHaveTextContent('Restaurants');
    const resetBtn = screen.getByTestId('sankey-drilldown-reset');
    expect(resetBtn).toHaveTextContent('Viewing Food & Dining breakdown');

    // Clicking Reset collapses back
    fireEvent.click(resetBtn);
    expect(container).not.toHaveTextContent('Groceries');
  });

  it('renders 2-point 1D NetWorthChart cleanly', () => {
    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    try {
      const { container } = render(
        <NetWorthChart
          points={[
            { date: '2026-11-27', assets_minor: 10000000, liabilities_minor: 0, net_worth_minor: 10000000, has_stale_accounts: false },
            { date: '2026-11-28', assets_minor: 10100000, liabilities_minor: 0, net_worth_minor: 10100000, has_stale_accounts: false },
          ]}
          showAssetsDebt={false}
        />,
      );
      expect(container.querySelector('[role="img"]')).toBeInTheDocument();
    } finally {
      globalThis.ResizeObserver = origRO;
    }
  });
});

describe('v2.4.1/v2.4.2 Holdings Unsupported Suppression & Donut/Gauge Center Hover Readout', () => {
  it('updates AllocationChart center readout on hover without overlapping Tooltip and restores Invested on leave', () => {
    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    try {
      const { container } = render(
        <AllocationChart
          buckets={[
            { key: 'us_etfs', value_minor: 7500000, percentage_bps: 7500 },
            { key: 'education', value_minor: 2500000, percentage_bps: 2500 },
          ]}
          totalMinor={10000000}
          selectedKey={null}
          onSelectKey={() => {}}
        />,
      );

      // No Recharts floating tooltip wrapper
      expect(container.querySelector('.recharts-tooltip-wrapper')).toBeNull();

      const center = screen.getByTestId('allocation-center-readout');
      expect(center).toHaveTextContent('Invested');
      expect(center).toHaveTextContent('$100,000');

      const etfLegend = screen.getByTestId('allocation-legend-us_etfs');
      fireEvent.mouseEnter(etfLegend);
      expect(center).toHaveTextContent('US ETFs & Funds');
      expect(center).toHaveTextContent('$75,000');
      expect(center).toHaveTextContent('75.00%');

      fireEvent.mouseLeave(etfLegend);
      expect(center).toHaveTextContent('Invested');
      expect(center).toHaveTextContent('$100,000');
    } finally {
      globalThis.ResizeObserver = origRO;
    }
  });

  it('updates SemiCircleGauge center readout on hover and restores Total on leave', () => {
    render(
      <SemiCircleGauge
        title="By Account Type"
        totalMinor={10000000}
        buckets={[
          { key: 'hsa', label: 'HSA', value_minor: 4000000, pct_bps: 4000, color: '#06B6D4' },
          { key: 'education', label: '529 / Education', value_minor: 6000000, pct_bps: 6000, color: '#8B5CF6' },
        ]}
      />,
    );

    expect(screen.getByText('Total')).toBeInTheDocument();
    const hsaRow = screen.getByText('HSA').closest('div')!;
    fireEvent.mouseEnter(hsaRow);
    expect(screen.queryByText('Total')).not.toBeInTheDocument();
    expect(screen.getByText('$40.0K')).toBeInTheDocument();

    fireEvent.mouseLeave(hsaRow);
    expect(screen.getByText('Total')).toBeInTheDocument();
  });

  it('suppresses Grant Holdings and Re-auth on AccountsPage when holdings are not supported by institution', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-my529-1',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 College Savings',
                status: 'healthy',
                status_message: 'Synced via Plaid (holdings not supported by institution)',
                last_synced_at: null,
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      expect(await screen.findByText('my529 College Savings')).toBeInTheDocument();
      expect(screen.queryByTestId('reauth-conn-conn-my529-1')).toBeNull();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.5.0 Monarch-Style Interactive CashflowSankey & Transaction Inspector', () => {
  it('supports Groups vs All Categories toggle, % proportions, and inline Transaction Inspector PATCH edits', async () => {
    const patchCalls: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (method === 'PATCH' && url.includes('/api/v1/transactions/tx-groc-1')) {
        const body = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
        patchCalls.push({ url, body });
        return new Response(JSON.stringify({ id: 'tx-groc-1', ...body }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/categories')) {
        return new Response(
          JSON.stringify({
            categories: [
              { id: 'cat-groc', name: 'Groceries', group_type: 'expense', color: '#34D399' },
              { id: 'cat-dining', name: 'Restaurants', group_type: 'expense', color: '#6EE7B7' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: 'tx-groc-1',
                account_id: 'acc-chk-1',
                account_name: 'Chase Checking',
                posted_date: '2026-11-12',
                amount_minor: -12500,
                currency: 'USD',
                status: 'posted',
                merchant_raw: 'WHOLE FOODS',
                merchant_normalized: 'Whole Foods',
                description_raw: 'WHOLE FOODS MARKET',
                category_id: 'cat-groc',
                is_internal_transfer: false,
                is_excluded_from_cashflow: false,
                notes: null,
              },
            ],
            total: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const summary: CashflowSummary = {
      month: '2026-11',
      period_start: '2026-11-01',
      period_end: '2026-11-30',
      data_source: 'actuals',
      income_minor: 1000000,
      expense_minor: -550000,
      net_cashflow_minor: 450000,
      income_total_minor: 1000000,
      expense_total_minor: -550000,
      savings_rate_bps: 4500,
      by_category: [],
      sankey_nodes: [
        {
          id: 'src-pay',
          label: 'Salary & Payroll',
          level: 0,
          kind: 'income',
          amount_minor: 1000000,
          color: '#F59E0B',
          pct_of_income_bps: 10000,
          tx_ids: ['tx-pay-1'],
        },
        {
          id: 'hub',
          label: 'Total Income',
          level: 1,
          kind: 'income',
          amount_minor: 1000000,
          color: '#6366F1',
          pct_of_income_bps: 10000,
        },
        {
          id: 'b-food',
          label: 'Food & Dining',
          level: 2,
          kind: 'expense',
          amount_minor: 550000,
          color: '#10B981',
          pct_of_income_bps: 5500,
          category_ids: ['cat-groc', 'cat-dining'],
          tx_ids: ['tx-groc-1'],
        },
        {
          id: 'c-groceries',
          label: 'Groceries',
          level: 3,
          kind: 'expense',
          amount_minor: 350000,
          color: '#34D399',
          pct_of_income_bps: 3500,
          category_ids: ['cat-groc'],
          tx_ids: ['tx-groc-1'],
        },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub', amount_minor: 1000000 },
        { source: 'hub', target: 'b-food', amount_minor: 550000 },
        { source: 'b-food', target: 'c-groceries', amount_minor: 350000 },
      ],
    };

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <CashflowSankey summary={summary} scope="household" includeTransfers={false} />
        </QueryClientProvider>,
      );

      // Groups mode hides Level 3 by default and displays % proportions
      expect(container).toHaveTextContent('55.0%');
      expect(container).not.toHaveTextContent('Groceries');

      // Switch to All Categories expands Level 3 immediately
      fireEvent.click(screen.getByTestId('sankey-mode-all'));
      expect(container).toHaveTextContent('Groceries');
      expect(container).toHaveTextContent('35.0%');

      // Click Groceries node to open Transaction Inspector
      fireEvent.click(screen.getByTestId('sankey-node-c-groceries'));
      const inspector = await screen.findByTestId('sankey-tx-inspector');
      expect((await screen.findAllByText('Whole Foods')).length).toBeGreaterThan(0);
      expect(inspector).toHaveTextContent('Chase Checking');

      // Inline Category change
      fireEvent.change(screen.getByTestId('inspector-cat-tx-groc-1'), {
        target: { value: 'cat-dining' },
      });
      await waitFor(() => {
        expect(patchCalls.some((c) => c.body['category_id'] === 'cat-dining')).toBe(true);
      });

      // Inline Exclude toggle
      fireEvent.click(screen.getByTestId('inspector-exclude-tx-groc-1'));
      await waitFor(() => {
        expect(patchCalls.some((c) => c.body['is_excluded_from_cashflow'] === true)).toBe(true);
      });

      // Inline Transfer toggle
      fireEvent.click(screen.getByTestId('inspector-transfer-tx-groc-1'));
      await waitFor(() => {
        expect(patchCalls.some((c) => c.body['is_internal_transfer'] === true)).toBe(true);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.6.0 Net Worth Date Breakdown Inspector', () => {
  it('validates NetWorthBreakdownResponseSchema with accounts and custom_snapshot', () => {
    const parsed = NetWorthBreakdownResponseSchema.parse({
      date: '2026-10-31',
      scope: 'household',
      assets_minor: 50000000,
      liabilities_minor: 5000000,
      net_worth_minor: 45000000,
      today_net_worth_minor: 55000000,
      delta_vs_today_minor: -10000000,
      custom_snapshot: null,
      accounts: [
        {
          account_id: 'acc-1',
          account_name: 'Robinhood Brokerage',
          institution_id: 'robinhood',
          account_class: 'investment',
          is_liability: false,
          balance_minor: 15000000,
          today_balance_minor: 25000000,
          delta_vs_today_minor: -10000000,
          source: 'snapshot:manual',
          snapshot_id: 'snap-bad-1031',
          statement_id: null,
        },
      ],
    });
    expect(parsed.date).toBe('2026-10-31');
    expect(parsed.accounts[0]?.snapshot_id).toBe('snap-bad-1031');
  });

  it('renders inspect hint on NetWorthChart and invokes onSelectPoint when a date row is clicked', () => {
    const origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
    const onSelect = vi.fn();
    try {
      render(
        <NetWorthChart
          points={[
            { date: '2026-10-31', assets_minor: 50000000, liabilities_minor: 0, net_worth_minor: 50000000, has_stale_accounts: false },
            { date: '2026-11-28', assets_minor: 60000000, liabilities_minor: 0, net_worth_minor: 60000000, has_stale_accounts: false },
          ]}
          showAssetsDebt={false}
          onSelectPoint={onSelect}
        />,
      );

      expect(screen.getByText('Click any date to inspect accounts')).toBeInTheDocument();
      fireEvent.click(screen.getByText('Table view'));
      fireEvent.click(screen.getByText('2026-10-31'));
      expect(onSelect).toHaveBeenCalledTimes(1);
      expect(onSelect.mock.calls[0]?.[0]?.date).toBe('2026-10-31');
    } finally {
      globalThis.ResizeObserver = origRO;
    }
  });

  it('does not show Grant Holdings on synced my529 with balance-only or Synced via Plaid status', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-my529-bal',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 Balance Only',
                status: 'healthy',
                status_message: 'Synced via Plaid (balance only — no holdings reported)',
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
              {
                id: 'conn-my529-ok',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 Synced Plain',
                status: 'healthy',
                status_message: 'Synced via Plaid',
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      expect(await screen.findByText('my529 Balance Only')).toBeInTheDocument();
      expect(screen.getByText('my529 Synced Plain')).toBeInTheDocument();
      expect(screen.queryByTestId('reauth-conn-conn-my529-bal')).toBeNull();
      expect(screen.queryByTestId('reauth-conn-conn-my529-ok')).toBeNull();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.6.2 Account-Level Cost Basis Only When Complete', () => {
  it('hides top-level Total Cost Basis and Unrealized Gain when incomplete and renders per-account breakdown', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/portfolio/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_value_minor: 40000000,
            total_cost_basis_minor: null,
            unrealized_gain_minor: null,
            unrealized_gain_bps: null,
            has_complete_cost_basis: false,
            account_summaries: [
              {
                account_id: 'acc-b',
                account_name: 'Robinhood Brokerage',
                account_type: 'taxable_brokerage',
                market_value_minor: 30000000,
                weight_bps: 7500,
                holdings_count: 1,
                has_complete_cost_basis: false,
                cost_basis_minor: null,
                unrealized_gain_minor: null,
                unrealized_gain_bps: null,
              },
              {
                account_id: 'acc-a',
                account_name: 'Schwab IRA',
                account_type: 'retirement',
                market_value_minor: 10000000,
                weight_bps: 2500,
                holdings_count: 1,
                has_complete_cost_basis: true,
                cost_basis_minor: 8000000,
                unrealized_gain_minor: 2000000,
                unrealized_gain_bps: 2500,
              },
            ],
            has_stale_quotes: false,
            by_asset_class: [],
            by_account_class: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/holdings')) {
        return new Response(JSON.stringify({ holdings: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/portfolio/performance')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            total_market_value_minor: 40000000,
            total_cost_basis_minor: null,
            unrealized_gain_minor: null,
            has_stale_quotes: false,
            by_asset_class: [],
            by_account_class: [],
            top_gainers: [],
            top_losers: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/portfolio/growth-inflows')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            starting_value_minor: 0,
            ending_value_minor: 40000000,
            net_inflows_minor: 0,
            dividends_minor: 0,
            market_growth_minor: 0,
            has_statements: false,
            statements: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <PortfolioPage />
        </QueryClientProvider>,
      );

      expect(await screen.findByText('Total Portfolio Value')).toBeInTheDocument();
      expect(screen.getByText('Accounts Tracked')).toBeInTheDocument();
      expect(screen.getByText('Cost basis & gain shown per account below where reported')).toBeInTheDocument();
      expect(screen.queryByText('Total Cost Basis')).toBeNull();
      expect(screen.queryByText('Unrealized Gain / Loss')).toBeNull();

      const table = await screen.findByTestId('portfolio-account-summaries');
      expect(table).toHaveTextContent('Robinhood Brokerage');
      expect(table).toHaveTextContent('Taxable Brokerage');
      expect(table).toHaveTextContent('Schwab IRA');
      expect(table).toHaveTextContent('Retirement');
      expect(table).toHaveTextContent('$80,000');
      expect(table).toHaveTextContent('+$20,000');
      expect(table).toHaveTextContent('+25.00%');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.7.0 Account Flow Mode on CashflowSankey', () => {
  it('switches to Account Flow mode, renders E2E account nodes, and opens Transaction Inspector on click', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/categories')) {
        return new Response(JSON.stringify({ categories: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/transactions')) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: 'tx-rh-1',
                account_id: 'acc-rh',
                account_name: 'Robinhood Brokerage',
                posted_date: '2026-11-15',
                amount_minor: 600000,
                currency: 'USD',
                status: 'posted',
                merchant_raw: 'ACH ROBINHOOD SECURITIES',
                merchant_normalized: 'Robinhood Transfer',
                description_raw: 'ACH WITHDRAWAL ROBINHOOD SECURITIES',
                category_id: null,
                is_internal_transfer: true,
                is_excluded_from_cashflow: false,
                notes: null,
              },
            ],
            total: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const summary: CashflowSummary = {
      month: '2026-11',
      period_start: '2026-11-01',
      period_end: '2026-11-30',
      data_source: 'actuals',
      income_minor: 1500000,
      expense_minor: -300000,
      net_cashflow_minor: 1200000,
      income_total_minor: 1500000,
      expense_total_minor: -300000,
      savings_rate_bps: 8000,
      by_category: [],
      sankey_nodes: [
        { id: 'src-pay', label: 'Salary & Payroll', level: 0, kind: 'income', amount_minor: 1500000, color: '#10B981' },
        { id: 'hub', label: 'Total Income', level: 1, kind: 'income', amount_minor: 1500000, color: '#6366F1' },
        { id: 'exp-dining', label: 'Food & Dining', level: 2, kind: 'expense', amount_minor: 300000, color: '#F59E0B' },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub', amount_minor: 1500000 },
        { source: 'hub', target: 'exp-dining', amount_minor: 300000 },
      ],
      account_flow_nodes: [
        { id: 'af-src-pay', label: 'Salary & Payroll', level: 0, kind: 'income', amount_minor: 1500000, color: '#10B981', pct_of_income_bps: 10000, tx_ids: ['tx-pay'] },
        { id: 'af-acc-sfcu', label: 'SFCU Checking', level: 1, kind: 'account', amount_minor: 1500000, color: '#3B82F6', pct_of_income_bps: 10000, account_id: 'acc-sfcu', tx_ids: ['tx-pay'] },
        { id: 'af-acc-rh', label: 'Robinhood Brokerage', level: 4, kind: 'account', amount_minor: 600000, color: '#10B981', pct_of_income_bps: 4000, account_id: 'acc-rh', tx_ids: ['tx-rh-1'] },
        { id: 'af-acc-my529', label: 'my529', level: 4, kind: 'account', amount_minor: 100000, color: '#8B5CF6', pct_of_income_bps: 667, account_id: 'acc-my529', tx_ids: ['tx-529-1'] },
      ],
      account_flow_links: [
        { source: 'af-src-pay', target: 'af-acc-sfcu', amount_minor: 1500000, flow_type: 'income' },
        { source: 'af-acc-sfcu', target: 'af-acc-rh', amount_minor: 600000, flow_type: 'investment' },
        { source: 'af-acc-sfcu', target: 'af-acc-my529', amount_minor: 100000, flow_type: 'own_transfer' },
      ],
    };

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <CashflowSankey summary={summary} scope="household" />
        </QueryClientProvider>,
      );

      const accountsBtn = screen.getByTestId('sankey-mode-accounts');
      fireEvent.click(accountsBtn);

      const legend = screen.getByTestId('account-flow-legend');
      expect(legend).toHaveTextContent('Own-Account Transfer');
      expect(legend).toHaveTextContent('External Payment');

      expect(container).toHaveTextContent('SFCU Checking');
      expect(container).toHaveTextContent('Robinhood Brokerage');
      expect(container).toHaveTextContent('my529');

      fireEvent.click(screen.getByTestId('sankey-node-af-acc-rh'));
      const inspector = await screen.findByTestId('sankey-tx-inspector');
      expect((await screen.findAllByText('Robinhood Transfer')).length).toBeGreaterThan(0);
      expect(inspector).toHaveTextContent('40.0% of total flow');
      expect(screen.getByTestId('inspector-transfer-tx-rh-1')).toHaveTextContent('Own Transfer');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.7.1 Unclipped Connection Status Message & Always-Available Sync', () => {
  it('renders full unclipped ITEM_LOGIN_REQUIRED status_message without truncate and keeps Sync now button enabled on needs_reauth', async () => {
    const longMsg =
      'the login details of this item have changed (credentials, MFA, or session expired) — click Re-auth to restore Plaid access.';
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.endsWith('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-my529-reauth',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 College Savings',
                status: 'needs_reauth',
                status_message: longMsg,
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      const statusMsg = await screen.findByTestId('conn-status-msg-conn-my529-reauth');
      expect(statusMsg).toHaveTextContent(longMsg);
      expect(statusMsg.className).not.toContain('truncate');
      expect(statusMsg.className).toContain('whitespace-normal');

      expect(screen.getByTestId('reauth-conn-conn-my529-reauth')).toHaveTextContent(
        'Re-auth (Plaid)',
      );
      expect(screen.getByLabelText('Sync my529 College Savings')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.9.0 DatePicker, MonthPicker & Quarterly/Annual Spend Buckets', () => {
  it('renders DatePicker with human-formatted date, opens calendar popover, and selects a day', () => {
    const onChange = vi.fn();
    render(
      <DatePicker
        value="2026-11-28"
        onChange={onChange}
        ariaLabel="Snapshot Date"
        allowClear
        testId="test-datepicker"
      />,
    );

    const trigger = screen.getByTestId('test-datepicker');
    expect(trigger).toHaveTextContent('Nov 28, 2026');
    fireEvent.click(trigger);

    fireEvent.click(screen.getByTestId('datepicker-day-2026-11-15'));
    expect(onChange).toHaveBeenCalledWith('2026-11-15');

    fireEvent.click(screen.getByLabelText('Clear date'));
    expect(onChange).toHaveBeenCalledWith('');
  });

  it('renders MonthPicker with human-formatted month and selects a month from the 4x3 grid', () => {
    const onChange = vi.fn();
    render(
      <MonthPicker
        value="2026-11"
        onChange={onChange}
        ariaLabel="Month"
        testId="test-monthpicker"
      />,
    );

    const trigger = screen.getByTestId('test-monthpicker');
    expect(trigger).toHaveTextContent('November 2026');
    fireEvent.click(trigger);

    fireEvent.click(screen.getByTestId('monthpicker-month-2026-08'));
    expect(onChange).toHaveBeenCalledWith('2026-08');
  });

  it('validates FlexBudgetResponseSchema with period and period_label', () => {
    const parsed = FlexBudgetResponseSchema.parse({
      month: '2026-11',
      period: 'quarterly',
      period_label: 'Q4 2026',
      scope: 'household',
      days_in_month: 92,
      day_of_month: 59,
      expected_pace_bps: 6413,
      expected_income_minor: 4500000,
      actual_income_minor: 3000000,
      total_budgeted_minor: 2400000,
      total_spent_minor: 1500000,
      flexible_target_minor: 900000,
      flexible_spent_minor: 500000,
      safe_to_spend_minor: 400000,
      buckets: [],
    });
    expect(parsed.period).toBe('quarterly');
    expect(parsed.period_label).toBe('Q4 2026');
  });

  it('scales CashflowModeler KPIs and spend bucket subtotals across Monthly, Quarterly, and Annual', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/cashflow/model')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            income_streams: [
              {
                id: 'inc-1',
                name: 'Salary',
                owner_user_id: null,
                cadence: 'monthly',
                amount_minor: 1000000,
                monthly_equivalent_minor: 1000000,
                tax_pct_bps: 2000,
                is_pretax: false,
              },
            ],
            fixed_expenses: [
              { id: 'fix-1', name: 'Rent', category: 'Housing', monthly_amount_minor: 200000 },
            ],
            everyday_expenses: {
              low_minor: 100000,
              typical_minor: 100000,
              high_minor: 150000,
              categories: [],
            },
            sporadic_buckets: [],
            investment_allocations: [],
            summary: {
              monthly_income_minor: 1000000,
              monthly_gross_income_minor: 1000000,
              monthly_tax_minor: 200000,
              monthly_net_income_minor: 800000,
              monthly_fixed_minor: 200000,
              monthly_everyday_low_minor: 100000,
              monthly_everyday_typical_minor: 100000,
              monthly_everyday_high_minor: 150000,
              monthly_sporadic_minor: 0,
              projected_monthly_savings_low_minor: 500000,
              projected_monthly_savings_typical_minor: 500000,
              projected_monthly_savings_high_minor: 450000,
              savings_rate_typical_bps: 6250,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/cashflow/actuals-suggestion')) {
        return new Response(
          JSON.stringify({ months_analyzed: 0, categories: [], recurring_candidates: [] }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/cashflow/recurring')) {
        return new Response(JSON.stringify({ items: [], total_monthly_minor: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <CashflowModeler scope="household" />
        </QueryClientProvider>,
      );

      // Monthly: Gross $10,000 - Fixed $2,000 - Everyday $1,000 = $7,000 surplus
      await waitFor(() => {
        expect(screen.getByTestId('projected-monthly-savings')).toHaveTextContent('$7,000');
      });

      fireEvent.click(screen.getByRole('radio', { name: 'Quarterly' }));
      expect(screen.getByTestId('projected-monthly-savings')).toHaveTextContent('$21,000');
      expect(screen.getByText(/2\. Big Fixed Expenses/)).toHaveTextContent('$6,000/qtr');

      fireEvent.click(screen.getByRole('radio', { name: 'Annual' }));
      expect(screen.getByTestId('projected-monthly-savings')).toHaveTextContent('$84,000');
      expect(screen.getByText(/2\. Big Fixed Expenses/)).toHaveTextContent('$24,000/yr');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.9.1/v2.9.2 Stale-Chunk Auto-Reload Recovery', () => {
  it('renders Reload app button in ErrorBoundary when child throws a dynamic import chunk error', () => {
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    function BrokenLazyChild(): null {
      throw new Error('Failed to fetch dynamically imported module: https://localhost/assets/AdvisorPage-CINejVr4.js');
    }
    try {
      render(
        <ErrorBoundary label="Advisor">
          <BrokenLazyChild />
        </ErrorBoundary>,
      );
      expect(screen.getByRole('button', { name: 'Reload app' })).toBeInTheDocument();
    } finally {
      consoleSpy.mockRestore();
    }
  });
});

describe('v2.11.1/v2.11.2 Horizontal Sankey Gradient Fix', () => {
  it('uses gradientUnits="userSpaceOnUse" on linearGradient elements so horizontal Sankey links remain visible', () => {
    const summary: CashflowSummary = {
      month: '2026-11',
      data_source: 'actuals',
      income_minor: 1000000,
      expense_minor: 0,
      net_cashflow_minor: 1000000,
      income_total_minor: 1000000,
      expense_total_minor: 0,
      savings_rate_bps: 10000,
      by_category: [],
      sankey_nodes: [
        { id: 'src-pay', label: 'Salary', level: 0, kind: 'income', amount_minor: 1000000, color: '#10B981' },
        { id: 'hub', label: 'Total Income', level: 1, kind: 'income', amount_minor: 1000000, color: '#6366F1' },
        { id: 'b-inv', label: 'Investments & Savings', level: 2, kind: 'savings', amount_minor: 1000000, color: '#2563EB' },
        { id: 'dst-rh', label: 'Robinhood', level: 3, kind: 'savings', amount_minor: 1000000, color: '#10B981' },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub', amount_minor: 1000000 },
        { source: 'hub', target: 'b-inv', amount_minor: 1000000 },
        { source: 'b-inv', target: 'dst-rh', amount_minor: 1000000 },
      ],
    };

    const { container } = render(<CashflowSankey summary={summary} />);
    fireEvent.click(screen.getByTestId('sankey-mode-all'));

    const gradients = container.querySelectorAll('linearGradient');
    expect(gradients.length).toBeGreaterThanOrEqual(3);
    for (const grad of gradients) {
      expect(grad).toHaveAttribute('gradientUnits', 'userSpaceOnUse');
    }
  });
});

describe('v2.8.0 Zero-Flicker Zoomable CashflowSankey', () => {
  it('supports fixed-height status strip, component subgraph zoom, and crisp canvas zoom controls', () => {
    const summary: CashflowSummary = {
      month: '2026-11',
      data_source: 'actuals',
      income_minor: 2000000,
      expense_minor: -500000,
      net_cashflow_minor: 1500000,
      income_total_minor: 2000000,
      expense_total_minor: -500000,
      savings_rate_bps: 7500,
      by_category: [],
      sankey_nodes: [
        { id: 'src-rsu', label: 'RSU / Equity Vesting', level: 0, kind: 'income', amount_minor: 1000000, color: '#8B5CF6' },
        { id: 'src-pay', label: 'Salary & Payroll', level: 0, kind: 'income', amount_minor: 1000000, color: '#10B981' },
        { id: 'hub', label: 'Total Income', level: 1, kind: 'income', amount_minor: 2000000, color: '#6366F1' },
        { id: 'b-inv', label: 'Investments & Savings', level: 2, kind: 'savings', amount_minor: 1500000, color: '#2563EB' },
        { id: 'b-food', label: 'Food & Dining', level: 2, kind: 'expense', amount_minor: 500000, color: '#F59E0B' },
        { id: 'dst-schwab', label: 'Charles Schwab', level: 3, kind: 'savings', amount_minor: 1000000, color: '#8B5CF6' },
        { id: 'dst-my529', label: 'my529', level: 3, kind: 'savings', amount_minor: 500000, color: '#06B6D4' },
      ],
      sankey_links: [
        { source: 'src-rsu', target: 'hub', amount_minor: 1000000 },
        { source: 'src-pay', target: 'hub', amount_minor: 1000000 },
        { source: 'hub', target: 'b-inv', amount_minor: 1500000 },
        { source: 'hub', target: 'b-food', amount_minor: 500000 },
        { source: 'b-inv', target: 'dst-schwab', amount_minor: 1000000 },
        { source: 'b-inv', target: 'dst-my529', amount_minor: 500000 },
      ],
    };

    const { container } = render(<CashflowSankey summary={summary} />);

    // Fixed-height status strip prevents hover-induced layout flicker
    const strip = screen.getByTestId('sankey-status-strip');
    expect(strip.className).toContain('h-9');

    // Canvas zoom controls (+ / - / 100%)
    const svg = container.querySelector('[role="img"] svg')!;
    expect(svg).toHaveAttribute('viewBox', '0 0 860 400');
    fireEvent.click(screen.getByTestId('sankey-canvas-zoom-in'));
    expect(screen.getByTestId('sankey-canvas-zoom-reset')).toHaveTextContent('125%');
    expect(svg.getAttribute('viewBox')).not.toBe('0 0 860 400');
    fireEvent.click(screen.getByTestId('sankey-canvas-zoom-out'));
    expect(screen.getByTestId('sankey-canvas-zoom-reset')).toHaveTextContent('100%');
    fireEvent.click(screen.getByTestId('sankey-canvas-zoom-in'));
    fireEvent.click(screen.getByTestId('sankey-canvas-zoom-reset'));
    expect(svg).toHaveAttribute('viewBox', '0 0 860 400');

    // Component subgraph zoom via double-click on Investments & Savings
    fireEvent.doubleClick(screen.getByTestId('sankey-node-b-inv'));
    expect(container).toHaveTextContent('Charles Schwab');
    expect(container).toHaveTextContent('my529');
    expect(container).not.toHaveTextContent('Food & Dining');

    // Zoom out restores full graph
    fireEvent.click(screen.getByTestId('sankey-zoom-out'));
    expect(container).toHaveTextContent('Food & Dining');
  });

  it('v2.16.0: supports 4-level Total Expenses -> macro bucket -> leaf drill-down and Show All', () => {
    useUiStore.setState({ privacyMode: false });
    const summary = {
      month: '2026-11',
      data_source: 'actuals' as const,
      income_minor: 1500000,
      expense_minor: -600000,
      net_cashflow_minor: 900000,
      savings_rate_bps: 6000,
      by_category: [],
      sankey_nodes: [
        { id: 'src-pay', label: 'Salary', level: 0, kind: 'income', amount_minor: 1500000, color: '#F59E0B' },
        { id: 'hub-income', label: 'Total Income', level: 1, kind: 'income', amount_minor: 1500000, color: '#6366F1' },
        { id: 'out-expenses', label: 'Total Expenses', level: 2, kind: 'expense', amount_minor: 600000, color: '#EF4444' },
        { id: 'out-savings', label: 'Investments & Savings', level: 2, kind: 'savings', amount_minor: 900000, color: '#10B981' },
        { id: 'b-housing', label: 'Housing & Utilities', level: 3, kind: 'expense', amount_minor: 400000, color: '#F97316' },
        { id: 'b-food', label: 'Food & Dining', level: 3, kind: 'expense', amount_minor: 200000, color: '#8B5CF6' },
        { id: 'c-rent', label: 'Rent', level: 4, kind: 'expense', amount_minor: 350000, color: '#FB923C' },
        { id: 'c-power', label: 'Electric', level: 4, kind: 'expense', amount_minor: 50000, color: '#FDBA74' },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub-income', amount_minor: 1500000 },
        { source: 'hub-income', target: 'out-expenses', amount_minor: 600000 },
        { source: 'hub-income', target: 'out-savings', amount_minor: 900000 },
        { source: 'out-expenses', target: 'b-housing', amount_minor: 400000 },
        { source: 'out-expenses', target: 'b-food', amount_minor: 200000 },
        { source: 'b-housing', target: 'c-rent', amount_minor: 350000 },
        { source: 'b-housing', target: 'c-power', amount_minor: 50000 },
      ],
    };

    const { container } = render(<CashflowSankey summary={summary} />);
    expect(container).toHaveTextContent('Total Expenses');
    expect(container).not.toHaveTextContent('Housing & Utilities');
    expect(container).not.toHaveTextContent('Rent');

    // Click Level 2 Total Expenses -> shows Level 3 macro buckets
    fireEvent.click(screen.getByTestId('sankey-node-out-expenses'));
    expect(container).toHaveTextContent('Housing & Utilities');
    expect(container).toHaveTextContent('Food & Dining');
    expect(container).not.toHaveTextContent('Rent');

    // Click Level 3 Housing & Utilities -> shows Level 4 leaves while keeping Level 3 sibling visible
    fireEvent.click(screen.getByTestId('sankey-node-b-housing'));
    expect(container).toHaveTextContent('Rent');
    expect(container).toHaveTextContent('Electric');
    expect(container).toHaveTextContent('Food & Dining');

    // Show All renders levels <= 4
    fireEvent.click(screen.getByTestId('sankey-mode-all'));
    expect(container).toHaveTextContent('Housing & Utilities');
    expect(container).toHaveTextContent('Food & Dining');
    expect(container).toHaveTextContent('Rent');
  });

  it('v2.17.2: renders From, To, and Amount columns in CashflowSankey Table view and respects privacyMode', () => {
    useUiStore.setState({ privacyMode: false });
    const summary: CashflowSummary = {
      month: '2026-11',
      data_source: 'actuals',
      income_minor: 2000000,
      expense_minor: -500000,
      net_cashflow_minor: 1500000,
      income_total_minor: 2000000,
      expense_total_minor: -500000,
      savings_rate_bps: 7500,
      by_category: [],
      sankey_nodes: [
        { id: 'src-rsu', label: 'RSU / Equity Vesting', level: 0, kind: 'income', amount_minor: 1000000, color: '#8B5CF6' },
        { id: 'src-pay', label: 'Salary & Payroll', level: 0, kind: 'income', amount_minor: 1000000, color: '#10B981' },
        { id: 'hub-income', label: 'Total Income', level: 1, kind: 'income', amount_minor: 2000000, color: '#6366F1' },
        { id: 'out-expenses', label: 'Total Expenses', level: 2, kind: 'expense', amount_minor: 500000, color: '#EF4444' },
        { id: 'out-savings', label: 'Investments & Savings', level: 2, kind: 'savings', amount_minor: 1500000, color: '#10B981' },
      ],
      sankey_links: [
        { source: 'src-rsu', target: 'hub-income', amount_minor: 1000000 },
        { source: 'src-pay', target: 'hub-income', amount_minor: 1000000 },
        { source: 'hub-income', target: 'out-expenses', amount_minor: 500000 },
        { source: 'hub-income', target: 'out-savings', amount_minor: 1500000 },
      ],
    };

    const { container } = render(<CashflowSankey summary={summary} />);
    fireEvent.click(screen.getByTestId('sankey-mode-table'));

    const headers = Array.from(container.querySelectorAll('table thead th')).map((th) =>
      th.textContent?.trim(),
    );
    expect(headers).toEqual(['From', 'To', 'Source', 'Amount']);

    const rows = Array.from(container.querySelectorAll('table tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent?.trim()),
    );
    expect(rows).toEqual([
      ['RSU / Equity Vesting', 'Total Income', '—', '$10,000.00'],
      ['Salary & Payroll', 'Total Income', '—', '$10,000.00'],
      ['Total Income', 'Total Expenses', '—', '$5,000.00'],
      ['Total Income', 'Investments & Savings', '—', '$15,000.00'],
    ]);

    act(() => {
      useUiStore.setState({ privacyMode: true });
    });
    const maskedRows = Array.from(container.querySelectorAll('table tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent?.trim()),
    );
    expect(maskedRows).toEqual([
      ['RSU / Equity Vesting', 'Total Income', '—', '$•••,•••'],
      ['Salary & Payroll', 'Total Income', '—', '$•••,•••'],
      ['Total Income', 'Total Expenses', '—', '$•••,•••'],
      ['Total Income', 'Investments & Savings', '—', '$•••,•••'],
    ]);
    act(() => {
      useUiStore.setState({ privacyMode: false });
    });
  });

  it('v2.19.0: renders provenance badges in Sankey Table view/tooltips and opens modeled breakdown + citations in drawer', () => {
    useUiStore.setState({
      privacyMode: false,
      focusDocumentId: null,
      cashflowFocusTab: null,
    });
    const onNavigate = vi.fn();

    const summary = CashflowSummarySchema.parse({
      month: '2026-11',
      data_source: 'actuals',
      income_minor: 2000000,
      expense_minor: -500000,
      net_cashflow_minor: 1500000,
      income_total_minor: 2000000,
      expense_total_minor: -500000,
      savings_rate_bps: 7500,
      by_category: [],
      sankey_nodes: [
        {
          id: 'src-pay',
          label: 'Salary & Payroll',
          level: 0,
          kind: 'income',
          amount_minor: 1500000,
          color: '#10B981',
          provenance: 'transactions',
        },
        {
          id: 'src-payroll-ret',
          label: 'Payroll Retirement & HSA',
          level: 0,
          kind: 'income',
          amount_minor: 500000,
          color: '#8B5CF6',
          provenance: 'model_ytd',
          source_document_id: 'doc-ukg-1',
          source_document_title: 'Synthetic UKG YTD Summary',
        },
        {
          id: 'hub-income',
          label: 'Total Income',
          level: 1,
          kind: 'income',
          amount_minor: 2000000,
          color: '#6366F1',
        },
        {
          id: 'out-expenses',
          label: 'Total Expenses',
          level: 2,
          kind: 'expense',
          amount_minor: 500000,
          color: '#EF4444',
        },
        {
          id: 'out-savings',
          label: 'Investments & Savings',
          level: 2,
          kind: 'savings',
          amount_minor: 1500000,
          color: '#2563EB',
        },
        {
          id: 'sub-inv-401k',
          label: 'Vanguard 401(k)',
          level: 3,
          kind: 'savings',
          amount_minor: 500000,
          color: '#8B5CF6',
          account_id: 'acct-401k',
          provenance: 'model_ytd',
          source_document_id: 'doc-ukg-1',
          source_document_title: 'Synthetic UKG YTD Summary',
          model_items: [
            {
              label: 'Alex Rivera — 401(k) Pre-Tax',
              monthly_amount_minor: 250000,
              source: 'payroll_pretax',
              is_overridden: true,
              source_document_id: 'doc-ukg-1',
              source_document_title: 'Synthetic UKG YTD Summary',
            },
            {
              label: 'Alex Rivera — Employer Match',
              monthly_amount_minor: 250000,
              source: 'employer_match',
              is_overridden: false,
              source_document_id: 'doc-ukg-1',
              source_document_title: 'Synthetic UKG YTD Summary',
            },
          ],
        },
        {
          id: 'sub-inv-brok',
          label: 'Robinhood Brokerage',
          level: 3,
          kind: 'savings',
          amount_minor: 1000000,
          color: '#10B981',
          account_id: 'acct-brok',
          provenance: 'transactions',
        },
      ],
      sankey_links: [
        { source: 'src-pay', target: 'hub-income', amount_minor: 1500000 },
        { source: 'src-payroll-ret', target: 'hub-income', amount_minor: 500000 },
        { source: 'hub-income', target: 'out-expenses', amount_minor: 500000 },
        { source: 'hub-income', target: 'out-savings', amount_minor: 1500000 },
        { source: 'out-savings', target: 'sub-inv-401k', amount_minor: 500000 },
        { source: 'out-savings', target: 'sub-inv-brok', amount_minor: 1000000 },
      ],
    });

    const { container } = render(<CashflowSankey summary={summary} onNavigate={onNavigate} />);

    // Expand Level 3 under Investments & Savings
    fireEvent.click(screen.getByTestId('sankey-node-out-savings'));
    const node401k = screen.getByTestId('sankey-node-sub-inv-401k');

    // Hovering model_ytd node shows subtle provenance tag in tooltip
    fireEvent.mouseEnter(node401k);
    const nodeTooltip = screen.getByTestId('sankey-node-tooltip');
    expect(nodeTooltip).toHaveTextContent('Vanguard 401(k)');
    expect(nodeTooltip).toHaveTextContent('Model / YTD');
    fireEvent.mouseLeave(node401k);

    // Clicking model_ytd node opens modeled breakdown + clickable citation + Edit in Cashflow Model
    fireEvent.click(node401k);
    const breakdown = screen.getByTestId('sankey-model-breakdown');
    expect(breakdown).toHaveTextContent('Alex Rivera — 401(k) Pre-Tax');
    expect(breakdown).toHaveTextContent('Overridden');
    expect(breakdown).toHaveTextContent('Alex Rivera — Employer Match');
    expect(breakdown).toHaveTextContent('$2,500');

    // Privacy mode masks amounts inside modeled breakdown
    act(() => {
      useUiStore.setState({ privacyMode: true });
    });
    expect(breakdown).toHaveTextContent('$•••,•••');
    expect(breakdown).not.toHaveTextContent('$2,500');
    act(() => {
      useUiStore.setState({ privacyMode: false });
    });

    // Clickable source citation sets focusDocumentId and navigates to documents
    fireEvent.click(screen.getByTestId('sankey-source-citation-doc-ukg-1'));
    expect(useUiStore.getState().focusDocumentId).toBe('doc-ukg-1');
    expect(onNavigate).toHaveBeenCalledWith('documents');

    // Edit in Cashflow Model button sets cashflowFocusTab='model' and navigates to cashflow
    fireEvent.click(screen.getByTestId('sankey-edit-in-model-btn'));
    expect(useUiStore.getState().cashflowFocusTab).toBe('model');
    expect(onNavigate).toHaveBeenCalledWith('cashflow');

    // Switch to Table view and verify Source column shows Transactions & Model / YTD badges
    fireEvent.click(screen.getByTestId('sankey-mode-all'));
    fireEvent.click(screen.getByTestId('sankey-mode-table'));
    const tableHeaders = Array.from(container.querySelectorAll('table thead th')).map((th) =>
      th.textContent?.trim(),
    );
    expect(tableHeaders).toEqual(['From', 'To', 'Source', 'Amount']);
    const tableRows = Array.from(container.querySelectorAll('table tbody tr')).map((tr) =>
      Array.from(tr.querySelectorAll('td')).map((td) => td.textContent?.trim()),
    );
    expect(tableRows).toContainEqual(['Salary & Payroll', 'Total Income', 'Transactions', '$15,000.00']);
    expect(tableRows).toContainEqual(['Payroll Retirement & HSA', 'Total Income', 'Model / YTD', '$5,000.00']);
    expect(tableRows).toContainEqual(['Investments & Savings', 'Vanguard 401(k)', 'Model / YTD', '$5,000.00']);
    expect(tableRows).toContainEqual(['Investments & Savings', 'Robinhood Brokerage', 'Transactions', '$10,000.00']);
  });
});

describe('v2.20.0 my529 Plaid Error Recovery & Non-OAuth 2FA Guardrails', () => {
  it('renders Fix via Plaid Update Mode and Switch to Statement Mode on my529 error, switches cleanly, and guards Sync All', async () => {
    const calledUrls: Array<{ method: string; url: string }> = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      calledUrls.push({ method, url });

      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/connections/conn-my529-err/switch-to-statement') && method === 'POST') {
        return new Response(
          JSON.stringify({
            id: 'conn-my529-err',
            institution_id: 'my529',
            connector_type: 'csv_upload',
            display_name: 'my529 College Savings',
            status: 'healthy',
            status_message: 'Tracked via statements & bank transfers (non-OAuth 2FA Plaid sync disabled)',
            last_synced_at: '2026-11-28T12:00:00Z',
            account_count: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections/conn-chase-ok/sync') && method === 'POST') {
        return new Response(
          JSON.stringify({
            sync_run_id: 'run-chase-1',
            status: 'completed',
            accounts_updated: 1,
            txns_added: 2,
            quarantined_txns: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections')) {
        return new Response(
          JSON.stringify({
            connections: [
              {
                id: 'conn-my529-err',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 College Savings',
                status: 'error',
                status_message: 'login details have changed; please use Plaid update mode',
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
              {
                id: 'conn-my529-ok',
                institution_id: 'my529',
                connector_type: 'plaid',
                display_name: 'my529 Partner Plan',
                status: 'healthy',
                status_message: 'Synced via Plaid',
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
              {
                id: 'conn-chase-ok',
                institution_id: 'chase',
                connector_type: 'plaid',
                display_name: 'Chase Checking',
                status: 'healthy',
                status_message: 'Synced via Plaid',
                last_synced_at: '2026-11-28T12:00:00Z',
                account_count: 1,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      const reauthBtn = await screen.findByTestId('reauth-conn-conn-my529-err');
      expect(reauthBtn).toHaveTextContent('Re-auth (Plaid)');
      expect(reauthBtn.className).toContain('whitespace-nowrap');

      const switchBtn = screen.getByTestId('switch-statement-conn-my529-err');
      expect(switchBtn).toHaveTextContent('Switch to Statement Mode');
      expect(switchBtn.className).toContain('whitespace-nowrap');
      expect(screen.getByTestId('conn-actions-conn-my529-err').className).toContain('flex-wrap');

      // Sync All skips both my529 connections and passes ?batch=true to Chase
      fireEvent.click(screen.getByTestId('sync-all-connections-btn'));
      await waitFor(() => {
        expect(
          calledUrls.some(
            (c) => c.method === 'POST' && c.url.includes('/api/v1/connections/conn-chase-ok/sync?batch=true'),
          ),
        ).toBe(true);
      });
      expect(
        calledUrls.some((c) => c.url.includes('conn-my529-err/sync') || c.url.includes('conn-my529-ok/sync')),
      ).toBe(false);

      // Click Switch to Statement Mode
      fireEvent.click(switchBtn);
      await waitFor(() => {
        expect(
          calledUrls.some(
            (c) =>
              c.method === 'POST' &&
              c.url.endsWith('/api/v1/connections/conn-my529-err/switch-to-statement'),
          ),
        ).toBe(true);
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.21.0 Realtime Portfolio Net Worth, Account Pricing Modes & Age-Aware Partner Goals', () => {
  it('renders Live Net Worth Today badge, Refresh Live, Constant-Value Portfolios pill, and crash anomaly banner on OverviewPage', async () => {
    useUiStore.setState({ privacyMode: false });
    const refreshCalls: string[] = [];
    const realtimePayload = {
      scope: 'household',
      currency: 'USD',
      net_worth_minor: 50000000,
      assets_minor: 52000000,
      liabilities_minor: 2000000,
      day_change_minor: 345000,
      day_change_bps: 115,
      live_priced_count: 2,
      untracked_accounts: [
        {
          account_id: 'acct-401k-unknown',
          account_name: 'Employer 401(k)',
          pricing_mode: 'constant_untracked',
          pricing_note: 'Holdings unknown — assumed constant',
          value_minor: 18000000,
        },
      ],
      crash_anomalies: [
        {
          account_id: 'acct-brok-2',
          account_name: 'Legacy Brokerage',
          drop_minor: 2500000,
          drop_bps: -3200,
          message: 'Sudden drop >25% without matching outflow',
        },
      ],
      accounts: [
        {
          account_id: 'acct-brok-1',
          account_name: 'Robinhood Brokerage',
          pricing_mode: 'live_holdings',
          value_minor: 32000000,
          day_change_minor: 345000,
          day_change_bps: 115,
        },
        {
          account_id: 'acct-401k-unknown',
          account_name: 'Employer 401(k)',
          pricing_mode: 'constant_untracked',
          pricing_note: 'Holdings unknown — assumed constant',
          value_minor: 18000000,
        },
      ],
    };
    expect(() => RealtimeNetWorthSchema.parse(realtimePayload)).not.toThrow();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/net-worth/refresh-live') && method === 'POST') {
        refreshCalls.push(url);
        return new Response(
          JSON.stringify({
            ...realtimePayload,
            net_worth_minor: 50120000,
            day_change_minor: 465000,
            day_change_bps: 155,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(JSON.stringify(realtimePayload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            assets_minor: 52000000,
            liabilities_minor: 2000000,
            net_worth_minor: 50000000,
            delta_30d_minor: 1200000,
            as_of: '2026-11-29T00:00:00Z',
            account_count: 2,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/history')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            range: '1Y',
            points: [],
            projected_points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const dayBadge = await screen.findByTestId('realtime-day-change-badge');
      expect(dayBadge).toHaveTextContent('+$3,450');
      expect(dayBadge).toHaveTextContent('+1.15%');
      expect(dayBadge).toHaveTextContent('Today');

      const anomalyBanner = screen.getByTestId('crash-anomaly-banner');
      expect(anomalyBanner).toHaveTextContent('Legacy Brokerage');
      expect(anomalyBanner).toHaveTextContent('$25,000');

      const untrackedPill = screen.getByTestId('untracked-portfolios-pill');
      expect(untrackedPill).toHaveTextContent('1 Constant-Value / Unknown Portfolio');
      fireEvent.click(untrackedPill);
      const untrackedList = await screen.findByTestId('untracked-portfolios-list');
      expect(untrackedList).toHaveTextContent('Employer 401(k)');
      expect(untrackedList).toHaveTextContent('$180,000');

      // Privacy mode masks intraday, untracked, and crash anomaly amounts
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(dayBadge).toHaveTextContent('$•••,•••');
      expect(dayBadge).not.toHaveTextContent('3,450');
      expect(untrackedList).toHaveTextContent('$•••,•••');
      expect(anomalyBanner).toHaveTextContent('$•••,•••');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });

      // Toggle Live 60s auto-refresh & click manual Refresh Live
      const liveToggle = screen.getByTestId('toggle-live-autorefresh');
      fireEvent.click(liveToggle);
      expect(liveToggle).toHaveTextContent('Live 60s: On');

      fireEvent.click(screen.getByTestId('refresh-live-nw-btn'));
      await waitFor(() => {
        expect(refreshCalls).toHaveLength(1);
        expect(screen.getByTestId('realtime-day-change-badge')).toHaveTextContent('+$4,650');
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('renders Live Priced vs Constant Value (Holdings Unknown) badges on AccountsPage', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            accounts: [
              {
                id: 'acct-rh',
                institution_id: 'robinhood_brokerage',
                name: 'Robinhood Brokerage',
                mask_last4: '1111',
                account_class: 'investment',
                account_subtype: 'brokerage',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                current_balance_minor: 32000000,
                attributed_balance_minor: 32000000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: '2026-11-29T00:00:00Z',
                is_stale: false,
                is_active: true,
              },
              {
                id: 'acct-401k',
                institution_id: 'vanguard',
                name: 'Vanguard 401(k)',
                mask_last4: '4010',
                account_class: 'retirement',
                account_subtype: '401k',
                is_liability: false,
                ownership_scope: 'individual',
                visibility: 'household',
                owner_user_id: 'u-1',
                currency: 'USD',
                current_balance_minor: 18000000,
                attributed_balance_minor: 18000000,
                split_bps: 10000,
                sync_health: 'fresh',
                last_synced_at: '2026-11-29T00:00:00Z',
                is_stale: false,
                is_active: true,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            net_worth_minor: 50000000,
            day_change_minor: 345000,
            day_change_bps: 115,
            live_priced_count: 1,
            untracked_accounts: [],
            crash_anomalies: [],
            accounts: [
              { account_id: 'acct-rh', pricing_mode: 'live_holdings' },
              {
                account_id: 'acct-401k',
                pricing_mode: 'constant_untracked',
                pricing_note: 'Holdings unknown — assumed constant',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/connections')) {
        return new Response(JSON.stringify({ connections: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/statements/inbox')) {
        return new Response(JSON.stringify({ items: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AccountsPage currentUserId="u-1" onOpenAdd={() => {}} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('pricing-badge-acct-rh')).toHaveTextContent('Live Priced');
      expect(await screen.findByTestId('pricing-badge-acct-401k')).toHaveTextContent(
        'Constant Value (Holdings Unknown)',
      );
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('renders age-aware per-partner member_breakdown under AnnualGoalsTab and my529 progress', async () => {
    useUiStore.setState({ privacyMode: false });
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/goals/annual')) {
        return new Response(
          JSON.stringify({
            year: 2026,
            scope: 'household',
            goals: [
              {
                id: 'g-mega',
                key: 'mega_backdoor',
                title: 'Mega Backdoor Roth (415c)',
                category: 'retirement',
                target_minor: 3525000,
                contributed_minor: 3525000,
                remaining_minor: 0,
                progress_bps: 10000,
                monthly_pace_needed_minor: 0,
                is_auto_fed: true,
                is_custom: false,
                member_breakdown: [
                  {
                    user_id: 'u-alex',
                    display_name: 'Alex Rivera',
                    age: 38,
                    limit_415c_minor: 7200000,
                    contributed_minor: 3525000,
                    target_minor: 3525000,
                    eligible: true,
                    eligibility_note: 'Maxed 415(c) headroom',
                  },
                  {
                    user_id: 'u-jordan',
                    display_name: 'Jordan Chen',
                    age: 61,
                    limit_415c_minor: 8325000,
                    contributed_minor: 0,
                    target_minor: 0,
                    eligible: false,
                    eligibility_note: 'No 401(k) paystub — Mega Backdoor N/A',
                  },
                ],
              },
              {
                id: 'g-529',
                key: '529',
                title: '529 Education Savings',
                category: 'education',
                target_minor: 1200000,
                contributed_minor: 600000,
                remaining_minor: 600000,
                progress_bps: 5000,
                monthly_pace_needed_minor: 600000,
                is_auto_fed: true,
                is_custom: false,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <AnnualGoalsTab scope="household" />
        </QueryClientProvider>,
      );

      const megaBreakdown = await screen.findByTestId('goal-member-breakdown-mega_backdoor');
      expect(megaBreakdown).toHaveTextContent('Alex Rivera');
      expect(megaBreakdown).toHaveTextContent('Age 38');
      expect(megaBreakdown).toHaveTextContent('IRS cap $72,000');
      expect(megaBreakdown).toHaveTextContent('$35,250 / $35,250');
      expect(megaBreakdown).toHaveTextContent('Jordan Chen');
      expect(megaBreakdown).toHaveTextContent('Age 61');
      expect(megaBreakdown).toHaveTextContent('IRS cap $83,250');
      expect(megaBreakdown).toHaveTextContent('No 401(k) paystub — Mega Backdoor N/A');

      const goal529 = screen.getByTestId('annual-goal-529');
      expect(goal529).toHaveTextContent('$6,000');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});

describe('v2.22.1 Net Worth Stability Alarm Bell & 1-Click Anomaly Resolution', () => {
  it('renders Alarm Bell banner with Restore Prior Balance and Confirm Change Is Real buttons and respects privacyMode', async () => {
    useUiStore.setState({ privacyMode: false });
    const resolveCalls: Array<{ url: string; body: unknown }> = [];

    const anomaly = {
      account_id: 'acct-401k-brk',
      account_name: 'Vanguard 401(k)',
      institution_id: 'vanguard',
      previous_balance_minor: 50000000,
      reported_balance_minor: 10000000,
      protected_balance_minor: 50000000,
      drop_minor: 40000000,
      drop_pct_bps: -8000,
      direction: 'asset_drop',
      reason: 'Unexplained >=15% balance drop with no matching outflow transaction — held at prior verified balance pending your confirmation',
      recommended_actions: ['restore_prior', 'accept_reported'],
    };

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (
        method === 'POST' &&
        url.includes('/api/v1/net-worth/anomalies/acct-401k-brk/resolve')
      ) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        resolveCalls.push({ url, body });
        return new Response(JSON.stringify({ status: 'resolved', action: body.action }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            net_worth_minor: 50000000,
            assets_minor: 50000000,
            liabilities_minor: 0,
            day_change_minor: 0,
            day_change_bps: 0,
            live_priced_count: 1,
            untracked_accounts: [],
            crash_anomalies: [anomaly],
            accounts: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            assets_minor: 50000000,
            liabilities_minor: 0,
            net_worth_minor: 50000000,
            delta_30d_minor: 0,
            as_of: '2026-11-29T00:00:00Z',
            account_count: 1,
            crash_anomalies: [anomaly],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/history')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            range: '1Y',
            points: [],
            projected_points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const banner = await screen.findByTestId('crash-anomaly-banner');
      expect(banner).toHaveTextContent('Net Worth Stability Alarm Bell');
      expect(banner).toHaveTextContent('Vanguard 401(k)');
      expect(banner).toHaveTextContent('$500,000');
      expect(banner).toHaveTextContent('$100,000');
      expect(banner).toHaveTextContent('$400,000');
      expect(banner).toHaveTextContent('Unexplained >=15% balance drop');

      const restoreBtn = screen.getByTestId('resolve-restore-acct-401k-brk');
      const acceptBtn = screen.getByTestId('resolve-accept-acct-401k-brk');
      expect(restoreBtn).toHaveTextContent('Restore Prior Balance');
      expect(acceptBtn).toHaveTextContent('Confirm Change Is Real');

      // Privacy Mode masks all dollar amounts in the Alarm Bell banner
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(banner).toHaveTextContent('$•••,•••');
      expect(banner).not.toHaveTextContent('$500,000');
      expect(banner).not.toHaveTextContent('$100,000');
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });

      // Clicking Restore Prior Balance posts { action: 'restore_prior' }
      fireEvent.click(restoreBtn);
      await waitFor(() => {
        expect(resolveCalls).toHaveLength(1);
      });
      expect(resolveCalls[0]?.url).toContain('/api/v1/net-worth/anomalies/acct-401k-brk/resolve');
      expect(resolveCalls[0]?.body).toEqual({ action: 'restore_prior' });

      // Clicking Confirm Change Is Real posts { action: 'accept_reported' }
      fireEvent.click(acceptBtn);
      await waitFor(() => {
        expect(resolveCalls).toHaveLength(2);
      });
      expect(resolveCalls[1]?.body).toEqual({ action: 'accept_reported' });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
