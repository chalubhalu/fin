import type {
  AccountDTO,
  AdvisorRecommendation,
  AdvisorRecommendationsResponse,
  AnnualCalendarResponse,
  AnnualGoalsResponse,
  AuthMeResponse,
  BayesSuggestionDTO,
  CashflowAuditResponse,
  CashflowModelResponse,
  CashflowSummary,
  CategorizationRuleDTO,
  CategoryDTO,
  ChecklistItem,
  ChecklistResponse,
  ConnectionDTO,
  CreditSummaryResponse,
  DocumentAskResponse,
  DocumentPreviewResponse,
  EgressLogEntry,
  EstateReadinessResponse,
  FlexBudgetResponse,
  ForecastResponse,
  HealthResponse,
  HoldingDTO,
  HouseholdSummaryResponse,
  LoanAmortizationResponse,
  LoanAmortizationScheduleRow,
  NetWorthBreakdownResponse,
  NetWorthHistoryResponse,
  NetWorthPoint,
  PaystubSnapshotDTO,
  PendingAction,
  PortfolioPerformanceResponse,
  PortfolioQuantAnalytics,
  PortfolioSummary,
  PrivacyEgressResponse,
  RulePreviewResponse,
  RulePreviewSample,
  MonteCarloResponse,
  SchedulerStatusResponse,
  TaxEstimateResponse,
  TaxFiledReturn,
  TaxProfile,
  TransactionDTO,
  VaultBackupEntry,
  VaultBackupVerifyResponse,
  VaultBackupsResponse,
  VaultDocumentDTO,
  WealthStrategiesResponse,
} from '../types/api';
import {
  DEFAULT_FILING_STATUSES,
  DEFAULT_US_STATES,
  findFilingStatusOption,
  findTaxStateOption,
} from './tax-jurisdictions';

export {
  disableBrowserDemoMode,
  enableBrowserDemoMode,
  isBrowserDemoMode,
  isDemoModeLocked,
} from './demo-mode';

const HOUSEHOLD_ID = 'demo-hh-chen';
const ALEX_ID = 'demo-user-alex';
const JORDAN_ID = 'demo-user-jordan';

function isoDateOffset(daysDelta: number): string {
  const d = new Date();
  d.setHours(12, 0, 0, 0);
  d.setDate(d.getDate() + daysDelta);
  return d.toISOString().slice(0, 10);
}

function currentMonthKey(): string {
  return new Date().toISOString().slice(0, 7);
}

const DEMO_USERS: AuthMeResponse['user'][] = [
  {
    id: ALEX_ID,
    household_id: HOUSEHOLD_ID,
    email: 'alex@demo.fin.local',
    display_name: 'Alex Chen',
    role: 'primary',
    avatar_data_url: null,
    avatar_color: '#2563EB',
  },
  {
    id: JORDAN_ID,
    household_id: HOUSEHOLD_ID,
    email: 'jordan@demo.fin.local',
    display_name: 'Jordan Chen',
    role: 'partner',
    avatar_data_url: null,
    avatar_color: '#0D9488',
  },
];

const DEMO_HOUSEHOLD: AuthMeResponse['household'] = {
  id: HOUSEHOLD_ID,
  name: 'Alex & Jordan Chen Household',
  base_currency: 'USD',
  default_filing_status: 'mfj',
  default_tax_state: 'CA',
};

let demoLlmSettings = {
  provider: 'disabled',
  base_url: 'http://127.0.0.1:11434',
  model: 'gemma3:4b',
  default_model: 'gemma3:4b',
  timeout_seconds: 15,
  source: 'demo',
  recommended_models: [
    { id: 'gemma3:4b', label: 'Gemma 3 4B (Recommended Default — Fast, ~3.3 GB RAM)' },
    { id: 'gemma3:12b', label: 'Gemma 3 12B (High Accuracy — ~8.1 GB RAM)' },
    { id: 'qwen2.5:7b', label: 'Qwen 2.5 7B (Structured Math & Finance)' },
    { id: 'llama3.2:3b', label: 'Llama 3.2 3B (Ultra-Light CPU Friendly)' },
  ],
};

const DEMO_ACCOUNTS: AccountDTO[] = [
  {
    id: 'demo-acc-checking',
    institution_id: 'chase',
    custom_institution_name: null,
    institution_display_name: 'Chase',
    logo_data_url: null,
    name: 'Chase Sapphire Checking',
    mask_last4: '4102',
    account_class: 'depository',
    account_subtype: 'checking',
    is_liability: false,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 4_850_000,
    attributed_balance_minor: 4_850_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-savings',
    institution_id: 'stanford_fcu',
    custom_institution_name: null,
    institution_display_name: 'Stanford FCU',
    logo_data_url: null,
    name: 'Stanford FCU High-Yield Savings',
    mask_last4: '8821',
    account_class: 'depository',
    account_subtype: 'savings',
    is_liability: false,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: JORDAN_ID,
    owner_display_name: 'Jordan Chen',
    owner_avatar_color: '#0D9488',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 9_200_000,
    attributed_balance_minor: 9_200_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-taxable',
    institution_id: 'schwab',
    custom_institution_name: null,
    institution_display_name: 'Charles Schwab',
    logo_data_url: null,
    name: 'Schwab Joint Brokerage',
    mask_last4: '7319',
    account_class: 'investment',
    account_subtype: 'brokerage',
    is_liability: false,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 36_400_000,
    attributed_balance_minor: 36_400_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-401k-alex',
    institution_id: 'vanguard',
    custom_institution_name: null,
    institution_display_name: 'Vanguard',
    logo_data_url: null,
    name: 'Vanguard 401(k) — Alex',
    mask_last4: '5510',
    account_class: 'retirement',
    account_subtype: '401k',
    is_liability: false,
    ownership_scope: 'individual',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 48_200_000,
    attributed_balance_minor: 48_200_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-401k-jordan',
    institution_id: 'vanguard',
    custom_institution_name: null,
    institution_display_name: 'Vanguard',
    logo_data_url: null,
    name: 'Vanguard 401(k) — Jordan',
    mask_last4: '6194',
    account_class: 'retirement',
    account_subtype: '401k',
    is_liability: false,
    ownership_scope: 'individual',
    visibility: 'household',
    owner_user_id: JORDAN_ID,
    owner_display_name: 'Jordan Chen',
    owner_avatar_color: '#0D9488',
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 34_800_000,
    attributed_balance_minor: 34_800_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-hsa',
    institution_id: 'healthequity',
    custom_institution_name: null,
    institution_display_name: 'HealthEquity',
    logo_data_url: null,
    name: 'HealthEquity HSA',
    mask_last4: '2048',
    account_class: 'hsa',
    account_subtype: 'hsa',
    is_liability: false,
    ownership_scope: 'individual',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 2_850_000,
    attributed_balance_minor: 2_850_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-529',
    institution_id: 'my529',
    custom_institution_name: null,
    institution_display_name: 'my529',
    logo_data_url: null,
    name: 'my529 College Savings',
    mask_last4: '9031',
    account_class: '529',
    account_subtype: '529',
    is_liability: false,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: JORDAN_ID,
    owner_display_name: 'Jordan Chen',
    owner_avatar_color: '#0D9488',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 4_500_000,
    attributed_balance_minor: 4_500_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-home',
    institution_id: 'custom',
    custom_institution_name: 'Property Valuation',
    institution_display_name: 'Property Valuation',
    logo_data_url: null,
    name: 'Primary Residence',
    mask_last4: null,
    account_class: 'real_asset',
    account_subtype: 'real_estate',
    is_liability: false,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 98_500_000,
    attributed_balance_minor: 98_500_000,
    split_bps: 10000,
    sync_health: 'manual',
    last_synced_at: isoDateOffset(-3) + 'T18:00:00Z',
    is_stale: false,
    is_active: true,
    liability_detail: null,
  },
  {
    id: 'demo-acc-cc',
    institution_id: 'chase',
    custom_institution_name: null,
    institution_display_name: 'Chase',
    logo_data_url: null,
    name: 'Chase Sapphire Reserve',
    mask_last4: '3099',
    account_class: 'credit',
    account_subtype: 'credit_card',
    is_liability: true,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 320_000,
    attributed_balance_minor: 320_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: {
      liability_type: 'credit_card',
      apr_bps: 2199,
      minimum_payment_minor: 15_000,
      last_statement_balance_minor: 410_000,
      next_payment_due_date: isoDateOffset(14),
      last_payment_amount_minor: 410_000,
      is_overdue: false,
    },
  },
  {
    id: 'demo-acc-mortgage',
    institution_id: 'stanford_fcu',
    custom_institution_name: null,
    institution_display_name: 'Stanford FCU',
    logo_data_url: null,
    name: 'Stanford FCU Home Mortgage',
    mask_last4: '1180',
    account_class: 'loan',
    account_subtype: 'mortgage',
    is_liability: true,
    ownership_scope: 'shared',
    visibility: 'household',
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    owner_avatar_color: '#2563EB',
    shared_owners: [
      { user_id: ALEX_ID, display_name: 'Alex Chen', avatar_color: '#2563EB' },
      { user_id: JORDAN_ID, display_name: 'Jordan Chen', avatar_color: '#0D9488' },
    ],
    currency: 'USD',
    currency_exponent: 2,
    current_balance_minor: 42_500_000,
    attributed_balance_minor: 42_500_000,
    split_bps: 10000,
    sync_health: 'fresh',
    last_synced_at: new Date().toISOString(),
    is_stale: false,
    is_active: true,
    liability_detail: {
      liability_type: 'mortgage',
      apr_bps: 375,
      minimum_payment_minor: 365_000,
      next_payment_due_date: isoDateOffset(9),
      last_payment_amount_minor: 365_000,
      is_overdue: false,
      origination_principal_minor: 52_000_000,
      ytd_interest_paid_minor: 1_480_000,
      ytd_principal_paid_minor: 1_920_000,
      maturity_date: '2051-06-01',
    },
  },
];

const DEMO_HOLDINGS: HoldingDTO[] = [
  {
    id: 'demo-h-vti-schwab',
    account_id: 'demo-acc-taxable',
    account_name: 'Schwab Joint Brokerage',
    account_class: 'investment',
    symbol: 'VTI',
    name: 'Vanguard Total Stock Market ETF',
    asset_class: 'us_equity',
    quantity_decimal: '850.0000',
    unit_price_decimal: '296.00',
    market_value_minor: 25_160_000,
    cost_basis_minor: 19_200_000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 5_960_000,
    unrealized_gain_bps: 3104,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-vxus-schwab',
    account_id: 'demo-acc-taxable',
    account_name: 'Schwab Joint Brokerage',
    account_class: 'investment',
    symbol: 'VXUS',
    name: 'Vanguard Total International Stock ETF',
    asset_class: 'intl_equity',
    quantity_decimal: '1100.0000',
    unit_price_decimal: '64.00',
    market_value_minor: 7_040_000,
    cost_basis_minor: 5_900_000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 1_140_000,
    unrealized_gain_bps: 1932,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-sgov-schwab',
    account_id: 'demo-acc-taxable',
    account_name: 'Schwab Joint Brokerage',
    account_class: 'investment',
    symbol: 'SGOV',
    name: 'iShares 0-3 Month Treasury Bond ETF',
    asset_class: 'fixed_income',
    quantity_decimal: '420.0000',
    unit_price_decimal: '100.00',
    market_value_minor: 4_200_000,
    cost_basis_minor: 4_185_000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 15_000,
    unrealized_gain_bps: 36,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-vfiax-alex',
    account_id: 'demo-acc-401k-alex',
    account_name: 'Vanguard 401(k) — Alex',
    account_class: 'retirement',
    symbol: 'VFIAX',
    name: 'Vanguard 500 Index Admiral',
    asset_class: 'us_equity',
    quantity_decimal: '720.0000',
    unit_price_decimal: '550.00',
    market_value_minor: 39_600_000,
    cost_basis_minor: 27_400_000,
    cost_basis_method: 'average_cost',
    unrealized_gain_minor: 12_200_000,
    unrealized_gain_bps: 4453,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-vbtlx-alex',
    account_id: 'demo-acc-401k-alex',
    account_name: 'Vanguard 401(k) — Alex',
    account_class: 'retirement',
    symbol: 'VBTLX',
    name: 'Vanguard Total Bond Market Index',
    asset_class: 'fixed_income',
    quantity_decimal: '860.0000',
    unit_price_decimal: '100.00',
    market_value_minor: 8_600_000,
    cost_basis_minor: 8_420_000,
    cost_basis_method: 'average_cost',
    unrealized_gain_minor: 180_000,
    unrealized_gain_bps: 214,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-vfiax-jordan',
    account_id: 'demo-acc-401k-jordan',
    account_name: 'Vanguard 401(k) — Jordan',
    account_class: 'retirement',
    symbol: 'VFIAX',
    name: 'Vanguard 500 Index Admiral',
    asset_class: 'us_equity',
    quantity_decimal: '520.0000',
    unit_price_decimal: '550.00',
    market_value_minor: 28_600_000,
    cost_basis_minor: 20_800_000,
    cost_basis_method: 'average_cost',
    unrealized_gain_minor: 7_800_000,
    unrealized_gain_bps: 3750,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-vtiax-jordan',
    account_id: 'demo-acc-401k-jordan',
    account_name: 'Vanguard 401(k) — Jordan',
    account_class: 'retirement',
    symbol: 'VTIAX',
    name: 'Vanguard Total Intl Stock Index',
    asset_class: 'intl_equity',
    quantity_decimal: '1800.0000',
    unit_price_decimal: '34.44',
    market_value_minor: 6_200_000,
    cost_basis_minor: 5_400_000,
    cost_basis_method: 'average_cost',
    unrealized_gain_minor: 800_000,
    unrealized_gain_bps: 1481,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-hsa-vti',
    account_id: 'demo-acc-hsa',
    account_name: 'HealthEquity HSA',
    account_class: 'hsa',
    symbol: 'VTI',
    name: 'Vanguard Total Stock Market ETF (HSA)',
    asset_class: 'us_equity',
    quantity_decimal: '96.2838',
    unit_price_decimal: '296.00',
    market_value_minor: 2_850_000,
    cost_basis_minor: 2_180_000,
    cost_basis_method: 'fifo',
    unrealized_gain_minor: 670_000,
    unrealized_gain_bps: 3073,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'live',
  },
  {
    id: 'demo-h-my529',
    account_id: 'demo-acc-529',
    account_name: 'my529 College Savings',
    account_class: '529',
    symbol: 'MY529-ED2038',
    name: 'my529 Age-Based Aggressive Option',
    asset_class: 'target_date',
    quantity_decimal: '1500.0000',
    unit_price_decimal: '30.00',
    market_value_minor: 4_500_000,
    cost_basis_minor: 3_650_000,
    cost_basis_method: 'average_cost',
    unrealized_gain_minor: 850_000,
    unrealized_gain_bps: 2329,
    as_of: isoDateOffset(0),
    quote_as_of: new Date().toISOString(),
    price_is_stale: false,
    quote_source: 'statement',
  },
];

const FILED_RETURN_2025: TaxFiledReturn = {
  document_id: 'demo-doc-tax-2025',
  document_title: '2025 Chen Household Tax Return Packet.pdf',
  tax_year: 2025,
  page_count: 18,
  actuals: {
    fed_wages_minor: 39_800_000,
    fed_agi_minor: 42_150_000,
    fed_deduction_minor: 3_620_000,
    fed_taxable_income_minor: 38_530_000,
    fed_total_tax_minor: 7_980_000,
    fed_withheld_minor: 8_140_000,
    fed_estimated_paid_minor: 200_000,
    fed_refund_minor: 360_000,
    fed_owed_minor: 0,
    fed_effective_rate_bps: 1893,
    ca_agi_minor: 42_150_000,
    ca_taxable_income_minor: 38_920_000,
    ca_total_tax_minor: 3_410_000,
    ca_withheld_minor: 3_250_000,
    ca_refund_minor: 0,
    ca_owed_minor: 160_000,
    ca_effective_rate_bps: 809,
    combined_effective_rate_bps: 2702,
    ordinary_dividends_minor: 820_000,
    qualified_dividends_minor: 710_000,
    taxable_interest_minor: 410_000,
    net_capital_gain_minor: 1_120_000,
    niit_minor: 89_000,
    foreign_tax_credit_minor: 14_500,
    mortgage_interest_minor: 1_620_000,
    safe_harbor_fed_110_minor: 8_778_000,
    safe_harbor_ca_110_minor: 3_751_000,
  },
  sub_documents: [
    {
      sub_doc_id: 'demo-sub-1040',
      form_type: 'Form 1040',
      category_group: 'federal_return',
      title: 'Form 1040 U.S. Individual Income Tax Return',
      issuer: 'IRS',
      page_start: 1,
      page_end: 2,
      page_count: 2,
      citation_label: 'Form 1040 · pp. 1–2',
      key_metrics: {
        fed_agi_minor: 42_150_000,
        fed_taxable_income_minor: 38_530_000,
        fed_total_tax_minor: 7_980_000,
        fed_refund_minor: 360_000,
      },
      excerpt: 'Line 11 Adjusted Gross Income $421,500; Line 15 Taxable Income $385,300; Line 24 Total Tax $79,800.',
    },
    {
      sub_doc_id: 'demo-sub-sched-a',
      form_type: 'Schedule A',
      category_group: 'deductions_credits',
      title: 'Schedule A Itemized Deductions',
      issuer: 'IRS',
      page_start: 3,
      page_end: 4,
      page_count: 2,
      citation_label: 'Schedule A · pp. 3–4',
      key_metrics: {
        mortgage_interest_minor: 1_620_000,
        salt_capped_minor: 1_000_000,
        charitable_minor: 1_000_000,
      },
      excerpt: 'Itemized deductions total $36,200 ($16,200 mortgage interest, $10,000 SALT cap, $10,000 charitable).',
    },
    {
      sub_doc_id: 'demo-sub-sched-d',
      form_type: 'Schedule D',
      category_group: 'portfolio_tax',
      title: 'Schedule D Capital Gains and Losses',
      issuer: 'IRS',
      page_start: 5,
      page_end: 6,
      page_count: 2,
      citation_label: 'Schedule D · pp. 5–6',
      key_metrics: {
        net_capital_gain_minor: 1_120_000,
      },
      excerpt: 'Net long-term capital gain $11,200 from Schwab Joint Brokerage rebalancing lots.',
    },
    {
      sub_doc_id: 'demo-sub-ca540',
      form_type: 'CA Form 540',
      category_group: 'state_return',
      title: 'California Resident Income Tax Return (Form 540)',
      issuer: 'CA FTB',
      page_start: 7,
      page_end: 10,
      page_count: 4,
      citation_label: 'CA Form 540 · pp. 7–10',
      key_metrics: {
        ca_agi_minor: 42_150_000,
        ca_total_tax_minor: 3_410_000,
        ca_owed_minor: 160_000,
      },
      excerpt: 'CA Form 540 Total Tax $34,100; withholding $32,500; balance due $1,600.',
    },
    {
      sub_doc_id: 'demo-sub-w2-alex',
      form_type: 'Form W-2',
      category_group: 'income_forms',
      title: 'Form W-2 Wage and Tax Statement — Alex Chen',
      issuer: 'Northstar Systems',
      page_start: 11,
      page_end: 11,
      page_count: 1,
      citation_label: 'Form W-2 · p. 11',
      key_metrics: {
        wages_minor: 22_500_000,
        fed_withheld_minor: 4_820_000,
      },
      excerpt: 'Box 1 Wages $225,000; Box 12 Code D 401(k) $23,500; Code W HSA $4,150.',
    },
    {
      sub_doc_id: 'demo-sub-w2-jordan',
      form_type: 'Form W-2',
      category_group: 'income_forms',
      title: 'Form W-2 Wage and Tax Statement — Jordan Chen',
      issuer: 'Redwood Bio',
      page_start: 12,
      page_end: 12,
      page_count: 1,
      citation_label: 'Form W-2 · p. 12',
      key_metrics: {
        wages_minor: 17_300_000,
        fed_withheld_minor: 3_320_000,
      },
      excerpt: 'Box 1 Wages $173,000; Box 12 Code D 401(k) $23,500.',
    },
    {
      sub_doc_id: 'demo-sub-1099-schwab',
      form_type: 'Consolidated 1099',
      category_group: 'portfolio_tax',
      title: 'Consolidated Form 1099 (DIV / INT / B)',
      issuer: 'Charles Schwab',
      page_start: 13,
      page_end: 16,
      page_count: 4,
      citation_label: 'Consolidated 1099 · pp. 13–16',
      key_metrics: {
        ordinary_dividends_minor: 820_000,
        qualified_dividends_minor: 710_000,
        net_capital_gain_minor: 1_120_000,
      },
      excerpt: '1099-DIV Ordinary $8,200 (Qualified $7,100), 1099-INT $4,100, 1099-B long-term gains $11,200.',
    },
    {
      sub_doc_id: 'demo-sub-1098',
      form_type: 'Form 1098',
      category_group: 'deductions_credits',
      title: 'Form 1098 Mortgage Interest Statement',
      issuer: 'Stanford FCU',
      page_start: 17,
      page_end: 18,
      page_count: 2,
      citation_label: 'Form 1098 · pp. 17–18',
      key_metrics: {
        mortgage_interest_minor: 1_620_000,
      },
      excerpt: 'Box 1 Mortgage interest received from payer: $16,200 on primary residence.',
    },
  ],
  insights: [
    {
      id: 'demo-ins-rate',
      title: '27.02% Combined Effective Tax Rate',
      detail: '2025 Federal effective rate 18.93% ($79,800) + California 8.09% ($34,100) across $421,500 AGI.',
      tone: 'info',
      citation_label: 'Form 1040 · pp. 1–2',
      sub_doc_id: 'demo-sub-1040',
      page_start: 1,
    },
    {
      id: 'demo-ins-itemized',
      title: 'Itemizing Saved $6,200 vs Standard Deduction',
      detail: 'Schedule A itemized deductions reached $36,200 ($16,200 mortgage interest + $10,000 SALT + $10,000 charitable), exceeding the $30,000 MFJ standard deduction.',
      tone: 'positive',
      citation_label: 'Schedule A · pp. 3–4',
      sub_doc_id: 'demo-sub-sched-a',
      page_start: 3,
    },
    {
      id: 'demo-ins-safe-harbor',
      title: '2026 Safe Harbor Linked Automatically',
      detail: '110% prior-year safe harbor targets set to $87,780 Federal and $37,510 California for 2026.',
      tone: 'warning',
      citation_label: 'CA Form 540 · pp. 7–10',
      sub_doc_id: 'demo-sub-ca540',
      page_start: 7,
    },
  ],
};

// Mutable in-memory demo state for interactive mutations
const demoTaxProfiles: Record<number, TaxProfile> = {
  2025: {
    tax_year: 2025,
    filing_status: 'mfj',
    state: 'CA',
    dependents_count: 1,
    other_income_minor: 2_350_000,
    itemized_deductions_minor: 3_620_000,
    prior_year_fed_tax_minor: 7_400_000,
    prior_year_ca_tax_minor: 3_180_000,
    quarterly_payments_made_minor: 200_000,
  },
  2026: {
    tax_year: 2026,
    filing_status: 'mfj',
    state: 'CA',
    dependents_count: 1,
    other_income_minor: 2_400_000,
    itemized_deductions_minor: 3_620_000,
    prior_year_fed_tax_minor: 7_980_000,
    prior_year_ca_tax_minor: 3_410_000,
    quarterly_payments_made_minor: 350_000,
  },
};

const demoPaystubs: PaystubSnapshotDTO[] = [
  {
    id: 'demo-ps-alex',
    partner_user_id: ALEX_ID,
    partner_name: 'Alex Chen',
    source_type: 'pdf_upload',
    employer_name: 'Northstar Systems',
    pay_date: isoDateOffset(-5),
    tax_year: 2026,
    is_full_year_summary: false,
    ytd_gross_minor: 22_458_300,
    ytd_fed_withheld_minor: 4_810_000,
    ytd_ca_withheld_minor: 2_090_000,
    ytd_pretax_401k_minor: 2_350_000,
    ytd_pretax_hsa_minor: 415_000,
    ytd_529_minor: 0,
    ytd_regular_minor: 17_858_300,
    ytd_bonus_minor: 2_200_000,
    ytd_rsu_minor: 2_400_000,
    ytd_employer_401k_match_minor: 950_000,
    pay_periods_per_year: 24,
    periods_elapsed: 22,
  },
  {
    id: 'demo-ps-jordan',
    partner_user_id: JORDAN_ID,
    partner_name: 'Jordan Chen',
    source_type: 'pdf_upload',
    employer_name: 'Redwood Bio',
    pay_date: isoDateOffset(-5),
    tax_year: 2026,
    is_full_year_summary: false,
    ytd_gross_minor: 16_958_300,
    ytd_fed_withheld_minor: 3_340_000,
    ytd_ca_withheld_minor: 1_410_000,
    ytd_pretax_401k_minor: 2_350_000,
    ytd_pretax_hsa_minor: 0,
    ytd_529_minor: 0,
    ytd_regular_minor: 15_458_300,
    ytd_bonus_minor: 1_500_000,
    ytd_employer_401k_match_minor: 750_000,
    pay_periods_per_year: 24,
    periods_elapsed: 22,
  },
];

let demoChecklistItems: ChecklistItem[] = [
  {
    task_key: 'demo-verify-2025-tax',
    id: 'demo-verify-2025-tax',
    member_id: ALEX_ID,
    owner_user_id: ALEX_ID,
    owner_name: 'Alex Chen',
    owner_display_name: 'Alex Chen',
    title: 'Review 2025 Filed Return & 2026 110% Safe Harbor',
    description: 'Confirm Form 1040 ($79,800) and CA Form 540 ($34,100) prior-year safe harbors are applied to Q4 withholding.',
    category: 'tax',
    task_type: 'verify',
    status: 'completed',
    due_date: isoDateOffset(-7),
    action_route: '/tax',
    is_custom: false,
  },
  {
    task_key: 'demo-max-401k-jordan',
    id: 'demo-max-401k-jordan',
    member_id: JORDAN_ID,
    owner_user_id: JORDAN_ID,
    owner_name: 'Jordan Chen',
    owner_display_name: 'Jordan Chen',
    title: 'Confirm Final 2026 401(k) & my529 Contributions',
    description: 'Verify remaining year-end payroll deferral and $500/mo my529 contribution before Dec 31 cutoff.',
    category: 'retirement',
    task_type: 'decision',
    status: 'pending',
    due_date: isoDateOffset(18),
    action_route: '/forecast',
    is_custom: false,
  },
  {
    task_key: 'demo-rebalance-schwab',
    id: 'demo-rebalance-schwab',
    member_id: ALEX_ID,
    owner_user_id: ALEX_ID,
    owner_name: 'Alex Chen',
    owner_display_name: 'Alex Chen',
    title: 'Rebalance Taxable Schwab Allocation (+3.2% US Equity Drift)',
    description: 'Direct December surplus into VXUS & SGOV to restore 70/20/10 target weights without realizing short-term gains.',
    category: 'portfolio',
    task_type: 'decision',
    status: 'pending',
    due_date: isoDateOffset(12),
    action_route: '/portfolio',
    is_custom: false,
  },
  {
    task_key: 'demo-estate-beneficiaries',
    id: 'demo-estate-beneficiaries',
    member_id: JORDAN_ID,
    owner_user_id: JORDAN_ID,
    owner_name: 'Jordan Chen',
    owner_display_name: 'Jordan Chen',
    title: 'Verify Primary & Contingent Beneficiaries on Vanguard 401(k)',
    description: 'Annual check that trust & spousal designations match the household estate plan.',
    category: 'estate',
    task_type: 'verify',
    status: 'completed',
    due_date: isoDateOffset(-2),
    action_route: '/forecast',
    is_custom: false,
  },
  {
    task_key: 'demo-q4-ca-estimate',
    id: 'demo-q4-ca-estimate',
    member_id: ALEX_ID,
    owner_user_id: ALEX_ID,
    owner_name: 'Alex Chen',
    owner_display_name: 'Alex Chen',
    title: 'Schedule Q4 CA FTB Estimated Tax Payment ($2,850)',
    description: 'Covers 110% CA safe harbor for Q4 RSU vest withholding shortfall before Jan 15 deadline.',
    category: 'tax',
    task_type: 'input',
    status: 'pending',
    due_date: isoDateOffset(28),
    action_route: '/tax',
    is_custom: false,
  },
];

let demoPendingActions: PendingAction[] = [
  {
    id: 'demo-act-1',
    kind: 'expectation',
    severity: 'high',
    title: 'Q4 RSU Withholding Gap ($2,850 CA Safe Harbor)',
    description: 'Supplemental RSU withholding runs at 10.23% CA vs 11.3% marginal bracket. Review Q4 estimate.',
    cta_label: 'Review Tax Estimate',
    action_route: '/tax',
    document_id: 'demo-doc-tax-2025',
  },
  {
    id: 'demo-act-2',
    kind: 'clarification',
    severity: 'medium',
    title: 'Schwab US Equity Allocation +3.2% Over Target',
    description: 'Recent VTI gains shifted joint brokerage equity weight above your 70% IPS band.',
    cta_label: 'Inspect Portfolio',
    action_route: '/portfolio',
    document_id: null,
  },
];

let demoRecommendations: AdvisorRecommendation[] = [
  {
    id: 'demo-rec-1',
    pillar: 'tax',
    severity: 'high',
    title: 'Cover $2,850 California Safe Harbor Gap Before Jan 15',
    rationale: '2025 CA Form 540 total tax was $34,100 (110% safe harbor = $37,510). Current 2026 withholding + Q1–Q3 payments project $34,660.',
    impact_estimate: 'Avoids FTB underpayment penalty',
    action_label: 'Open Tax Worksheet',
    action_url: '/tax',
    dismissed: false,
  },
  {
    id: 'demo-rec-2',
    pillar: 'portfolio',
    severity: 'medium',
    title: 'Direct Monthly Surplus to International Equity (VXUS)',
    rationale: 'US Equity sits at 74.2% of invested assets vs 70.0% policy target. Routing $2,500/mo into VXUS restores balance tax-efficiently.',
    impact_estimate: 'Zero capital-gains tax rebalance',
    action_label: 'Review Allocation',
    action_url: '/portfolio',
    dismissed: false,
  },
  {
    id: 'demo-rec-3',
    pillar: 'cashflow',
    severity: 'low',
    title: 'Shift $20,000 Excess Checking Cash to HYSA or SGOV',
    rationale: 'Checking holds $48,500 (~3.5 months of spend). Moving $20,000 to Stanford FCU HYSA / SGOV yields ~4.45% APY.',
    impact_estimate: '+$890/yr risk-free yield',
    action_label: 'Inspect Cashflow',
    action_url: '/cashflow',
    dismissed: false,
  },
  {
    id: 'demo-rec-4',
    pillar: 'forecast',
    severity: 'low',
    title: 'On Track for Age-58 Financial Independence ($6.4M Projected)',
    rationale: 'At 41.0% savings rate and 7.0% nominal return, household reaches $4.8M real net worth target 2 years ahead of schedule.',
    impact_estimate: '96% funded trajectory',
    action_label: 'Explore Forecast',
    action_url: '/forecast',
    dismissed: false,
  },
];

const DEMO_DOCUMENTS: VaultDocumentDTO[] = [
  {
    id: 'demo-doc-tax-2025',
    household_id: HOUSEHOLD_ID,
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    series_key: 'tax-2025-packet',
    title: '2025 Chen Household Tax Return Packet',
    category: 'tax_returns',
    document_date: '2026-04-08',
    version_number: 1,
    filename: '2025-chen-household-tax-packet.pdf',
    file_ext: '.pdf',
    sha256: 'demo-sha256-tax-2025-synthetic',
    byte_size: 2_480_192,
    visibility: 'household',
    structured_summary: {
      tax_year: 2025,
      tax_packet: {
        tax_year: 2025,
        page_count: FILED_RETURN_2025.page_count,
        actuals: FILED_RETURN_2025.actuals,
        sub_documents: FILED_RETURN_2025.sub_documents,
        insights: FILED_RETURN_2025.insights,
      },
    },
    raw_text_char_count: 48200,
    notes_count: 1,
    notes: [
      {
        id: 'demo-note-1',
        document_id: 'demo-doc-tax-2025',
        author_user_id: ALEX_ID,
        author_display_name: 'Alex Chen',
        note_text: 'CPA confirmed Form 1040 + CA Form 540 safe harbor numbers for 2026 planning.',
        directive_tag: 'tax_hint',
        created_at: '2026-04-09T18:10:00Z',
        updated_at: '2026-04-09T18:10:00Z',
      },
    ],
    routed_targets: ['tax'],
    pending_clarifications: [],
    has_raw_file: false,
    created_at: '2026-04-09T18:00:00Z',
  },
  {
    id: 'demo-doc-paystub-alex',
    household_id: HOUSEHOLD_ID,
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    series_key: 'paystub-northstar',
    title: 'Northstar Systems YTD Paystub — Alex Chen',
    category: 'paystubs_w2',
    document_date: isoDateOffset(-5),
    version_number: 1,
    filename: 'northstar-paystub-ytd-alex.pdf',
    file_ext: '.pdf',
    sha256: 'demo-sha256-paystub-alex-synthetic',
    byte_size: 184_320,
    visibility: 'household',
    structured_summary: {
      employer_name: 'Northstar Systems',
      ytd_gross_minor: 22_458_300,
      ytd_fed_withheld_minor: 4_810_000,
      ytd_ca_withheld_minor: 2_090_000,
    },
    raw_text_char_count: 4200,
    notes_count: 0,
    notes: [],
    routed_targets: ['tax', 'cashflow'],
    pending_clarifications: [],
    has_raw_file: false,
    created_at: isoDateOffset(-5) + 'T17:00:00Z',
  },
  {
    id: 'demo-doc-schwab-stmt',
    household_id: HOUSEHOLD_ID,
    owner_user_id: ALEX_ID,
    owner_display_name: 'Alex Chen',
    series_key: 'stmt-schwab-joint',
    title: 'Charles Schwab Joint Brokerage Monthly Statement',
    category: 'portfolio_statements',
    document_date: isoDateOffset(-12),
    version_number: 1,
    filename: 'schwab-joint-brokerage-statement.pdf',
    file_ext: '.pdf',
    sha256: 'demo-sha256-schwab-stmt-synthetic',
    byte_size: 412_900,
    visibility: 'household',
    structured_summary: {
      linked_account_id: 'demo-acc-taxable',
      ending_balance_minor: 36_400_000,
    },
    raw_text_char_count: 9100,
    notes_count: 0,
    notes: [],
    routed_targets: ['portfolio'],
    pending_clarifications: [],
    has_raw_file: false,
    created_at: isoDateOffset(-12) + 'T16:30:00Z',
  },
];

let demoCategories: CategoryDTO[] = [
  { id: 'cat-salary', name: 'Salary & Payroll', group_type: 'income', color: '#10B981' },
  { id: 'cat-dividends', name: 'Dividends & Interest', group_type: 'income', color: '#3B82F6' },
  { id: 'cat-housing', name: 'Housing & Mortgage', group_type: 'expense', color: '#F59E0B' },
  { id: 'cat-childcare', name: 'Childcare & Education', group_type: 'expense', color: '#F97316' },
  { id: 'cat-groceries', name: 'Groceries & Dining', group_type: 'expense', color: '#EF4444' },
  { id: 'cat-utilities', name: 'Utilities & Auto', group_type: 'expense', color: '#64748B' },
  { id: 'cat-invest', name: 'Investment Transfer', group_type: 'transfer', color: '#6366F1' },
];

let demoRules: CategorizationRuleDTO[] = [
  {
    id: 'demo-rule-1',
    name: "Trader Joe's -> Groceries",
    priority: 10,
    match_field: 'merchant',
    match_operator: 'contains',
    match_value: 'TRADER JOE',
    account_id: null,
    match_field_2: null,
    match_operator_2: null,
    match_value_2: null,
    match_combinator: 'AND',
    amount_direction: 'outflow',
    assign_category_id: 'cat-groceries',
    assign_merchant_name: "Trader Joe's",
    mark_as_transfer: false,
    is_active: true,
    stop_processing: true,
  },
  {
    id: 'demo-rule-2',
    name: 'PG&E -> Utilities',
    priority: 20,
    match_field: 'any',
    match_operator: 'contains',
    match_value: 'PG&E',
    account_id: null,
    match_field_2: null,
    match_operator_2: null,
    match_value_2: null,
    match_combinator: 'AND',
    amount_direction: 'outflow',
    assign_category_id: 'cat-utilities',
    assign_merchant_name: 'PG&E Utilities',
    mark_as_transfer: false,
    is_active: true,
    stop_processing: true,
  },
];

let demoTransactions: TransactionDTO[] = [
  {
    id: 'demo-tx-1',
    account_id: 'demo-acc-checking',
    account_name: 'Chase Sapphire Checking',
    account_mask_last4: '4102',
    institution_id: 'chase',
    posted_date: isoDateOffset(-1),
    amount_minor: 685_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'NORTHSTAR SYSTEMS PAYROLL',
    merchant_normalized: 'Northstar Systems Payroll',
    description_raw: 'DIRECT DEP NORTHSTAR SYSTEMS',
    category_id: 'cat-salary',
    category_name: 'Salary & Payroll',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['payroll'],
  },
  {
    id: 'demo-tx-2',
    account_id: 'demo-acc-checking',
    account_name: 'Chase Sapphire Checking',
    account_mask_last4: '4102',
    institution_id: 'chase',
    posted_date: isoDateOffset(-2),
    amount_minor: 495_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'REDWOOD BIO PAYROLL',
    merchant_normalized: 'Redwood Bio Payroll',
    description_raw: 'DIRECT DEP REDWOOD BIO',
    category_id: 'cat-salary',
    category_name: 'Salary & Payroll',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['payroll'],
  },
  {
    id: 'demo-tx-3',
    account_id: 'demo-acc-checking',
    account_name: 'Chase Sapphire Checking',
    account_mask_last4: '4102',
    institution_id: 'chase',
    posted_date: isoDateOffset(-3),
    amount_minor: -365_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'STANFORD FCU MORTGAGE',
    merchant_normalized: 'Stanford FCU Mortgage',
    description_raw: 'MORTGAGE PAYMENT AUTOPAY',
    category_id: 'cat-housing',
    category_name: 'Housing & Mortgage',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['recurring'],
  },
  {
    id: 'demo-tx-4',
    account_id: 'demo-acc-checking',
    account_name: 'Chase Sapphire Checking',
    account_mask_last4: '4102',
    institution_id: 'chase',
    posted_date: isoDateOffset(-4),
    amount_minor: -250_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'SCHWAB BROKERAGE TRANSFER',
    merchant_normalized: 'Schwab Joint Brokerage',
    description_raw: 'ACH TRANSFER TO SCHWAB 7319',
    category_id: 'cat-invest',
    category_name: 'Investment Transfer',
    is_internal_transfer: true,
    is_excluded_from_cashflow: true,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: [],
  },
  {
    id: 'demo-tx-5',
    account_id: 'demo-acc-cc',
    account_name: 'Chase Sapphire Reserve',
    account_mask_last4: '3099',
    institution_id: 'chase',
    posted_date: isoDateOffset(-2),
    amount_minor: -24_850,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'TRADER JOES #104',
    merchant_normalized: "Trader Joe's",
    description_raw: "TRADER JOE'S GROCERY",
    category_id: 'cat-groceries',
    category_name: 'Groceries & Dining',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['groceries'],
  },
  {
    id: 'demo-tx-6',
    account_id: 'demo-acc-cc',
    account_name: 'Chase Sapphire Reserve',
    account_mask_last4: '3099',
    institution_id: 'chase',
    posted_date: isoDateOffset(-5),
    amount_minor: -220_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'BRIGHT HORIZONS EARLY ED',
    merchant_normalized: 'Bright Horizons Childcare',
    description_raw: 'MONTHLY CHILDCARE TUITION',
    category_id: 'cat-childcare',
    category_name: 'Childcare & Education',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['recurring'],
  },
  {
    id: 'demo-tx-7',
    account_id: 'demo-acc-cc',
    account_name: 'Chase Sapphire Reserve',
    account_mask_last4: '3099',
    institution_id: 'chase',
    posted_date: isoDateOffset(-6),
    amount_minor: -18_400,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'PACIFIC GAS & ELECTRIC',
    merchant_normalized: 'PG&E Utilities',
    description_raw: 'PG&E AUTOPAY',
    category_id: 'cat-utilities',
    category_name: 'Utilities & Auto',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['utility'],
  },
  {
    id: 'demo-tx-8',
    account_id: 'demo-acc-taxable',
    account_name: 'Schwab Joint Brokerage',
    account_mask_last4: '7319',
    institution_id: 'schwab',
    posted_date: isoDateOffset(-8),
    amount_minor: 60_000,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'VTI QUARTERLY DIVIDEND',
    merchant_normalized: 'Vanguard ETF Dividend',
    description_raw: 'QUALIFIED DIVIDEND VTI',
    category_id: 'cat-dividends',
    category_name: 'Dividends & Interest',
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: true,
    notes: null,
    parent_transaction_id: null,
    tags: ['dividend'],
    receipt_document_id: null,
  },
  {
    id: 'demo-tx-9',
    account_id: 'demo-acc-cc',
    account_name: 'Chase Sapphire Reserve',
    account_mask_last4: '3099',
    institution_id: 'chase',
    posted_date: isoDateOffset(-1),
    amount_minor: -9_650,
    currency: 'USD',
    status: 'posted',
    merchant_raw: 'TRADER JOES #205',
    merchant_normalized: "Trader Joe's",
    description_raw: "TRADER JOE'S GROCERY MARKET",
    category_id: null,
    category_name: null,
    is_internal_transfer: false,
    is_excluded_from_cashflow: false,
    is_reviewed: false,
    notes: null,
    parent_transaction_id: null,
    tags: [],
    receipt_document_id: null,
  },
];

function computeDemoBayesSuggestions(
  scope: 'household' | 'mine' | 'partner',
  minConfidenceBps: number,
): BayesSuggestionDTO[] {
  const visibleIds = new Set(getScopeAccounts(scope).map((a) => a.id));
  const pool = demoTransactions.filter(
    (t) =>
      t.status !== 'removed' &&
      t.status !== 'split_parent' &&
      visibleIds.has(t.account_id),
  );
  const categorized = pool.filter((t) => Boolean(t.category_id));
  const uncategorized = pool.filter((t) => !t.category_id && !t.is_internal_transfer);

  const tokenize = (tx: TransactionDTO): string[] =>
    `${tx.merchant_normalized ?? ''} ${tx.merchant_raw} ${tx.description_raw}`
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((w) => w.length >= 3);

  const suggestions: BayesSuggestionDTO[] = [];
  for (const tx of uncategorized) {
    const tokens = tokenize(tx);
    const sameSign = categorized.filter((c) =>
      tx.amount_minor < 0 ? c.amount_minor < 0 : c.amount_minor > 0,
    );
    let bestCatId: string | null = null;
    let bestCatName = '';
    let bestMatched: string[] = [];
    let bestScore = 0;

    for (const candidate of sameSign) {
      if (!candidate.category_id) continue;
      const candTokens = new Set(tokenize(candidate));
      const matched = tokens.filter((t) => candTokens.has(t));
      const score = matched.length;
      if (score > bestScore) {
        bestScore = score;
        bestCatId = candidate.category_id;
        bestCatName =
          demoCategories.find((c) => c.id === candidate.category_id)?.name ??
          candidate.category_name ??
          'Categorized';
        bestMatched = Array.from(new Set(matched));
      }
    }

    const confidenceBps = bestScore >= 2 ? 9300 : bestScore === 1 ? 8200 : 0;
    if (bestCatId && confidenceBps >= minConfidenceBps) {
      suggestions.push({
        transaction_id: tx.id,
        suggested_category_id: bestCatId,
        suggested_category_name: bestCatName,
        confidence_bps: confidenceBps,
        matched_tokens: bestMatched,
      });
    }
  }
  return suggestions;
}

function runAmortizationSchedule(
  principalMinor: number,
  aprBps: number,
  termMonths: number,
  extraMonthlyMinor: number,
) {
  const safePrincipal = Math.max(0, Math.trunc(principalMinor));
  const safeTerm = Math.max(1, Math.min(600, Math.trunc(termMonths)));
  const monthlyRate = aprBps / 10000 / 12;
  const basePayment =
    safePrincipal === 0
      ? 0
      : monthlyRate === 0
        ? Math.round(safePrincipal / safeTerm)
        : Math.round(
            (safePrincipal * monthlyRate * Math.pow(1 + monthlyRate, safeTerm)) /
              (Math.pow(1 + monthlyRate, safeTerm) - 1),
          );

  const schedule: LoanAmortizationScheduleRow[] = [];
  let balance = safePrincipal;
  let totalInterest = 0;
  let month = 0;
  const baseDate = new Date();
  baseDate.setDate(1);

  while (balance > 0 && month < safeTerm + 120) {
    month += 1;
    const interest = Math.round(balance * monthlyRate);
    const desiredPayment = basePayment + Math.max(0, Math.trunc(extraMonthlyMinor));
    const maxPayoff = balance + interest;
    const payment = Math.min(desiredPayment, maxPayoff);
    const principalPaid = payment - interest;
    balance = Math.max(0, balance - principalPaid);
    totalInterest += interest;
    const d = new Date(baseDate.getFullYear(), baseDate.getMonth() + month, 1);
    schedule.push({
      month,
      date: d.toISOString().slice(0, 10),
      payment_minor: payment,
      principal_minor: principalPaid,
      interest_minor: interest,
      remaining_balance_minor: balance,
    });
  }

  return {
    basePayment,
    remainingMonths: schedule.length,
    totalInterest,
    payoffDate: schedule[schedule.length - 1]?.date ?? baseDate.toISOString().slice(0, 10),
    schedule,
  };
}

function computeDemoLoanAmortization(
  accountId: string,
  principalMinor: number,
  aprBps: number,
  termMonths: number,
  extraMonthlyMinor: number,
): LoanAmortizationResponse {
  const baseline = runAmortizationSchedule(principalMinor, aprBps, termMonths, 0);
  const accelerated =
    extraMonthlyMinor > 0
      ? runAmortizationSchedule(principalMinor, aprBps, termMonths, extraMonthlyMinor)
      : baseline;
  const monthsSaved = Math.max(0, baseline.remainingMonths - accelerated.remainingMonths);
  const interestSaved = Math.max(0, baseline.totalInterest - accelerated.totalInterest);

  return {
    account_id: accountId,
    principal_minor: Math.max(0, Math.trunc(principalMinor)),
    apr_bps: Math.max(0, Math.trunc(aprBps)),
    term_months: Math.max(1, Math.trunc(termMonths)),
    extra_monthly_minor: Math.max(0, Math.trunc(extraMonthlyMinor)),
    monthly_payment_minor: baseline.basePayment,
    remaining_months: accelerated.remainingMonths,
    payoff_date: baseline.payoffDate,
    total_interest_minor: accelerated.totalInterest,
    months_saved: monthsSaved,
    interest_saved_minor: interestSaved,
    accelerated_payoff_date: extraMonthlyMinor > 0 ? accelerated.payoffDate : null,
    schedule: accelerated.schedule,
  };
}

function demoClauseMatches(
  tx: TransactionDTO,
  field: string,
  operator: string,
  value: string,
): boolean {
  const v = value.trim();
  if (!v) return false;
  const targets =
    field === 'merchant'
      ? [tx.merchant_normalized ?? tx.merchant_raw]
      : field === 'description'
        ? [tx.description_raw]
        : [tx.merchant_normalized ?? tx.merchant_raw, tx.description_raw];
  return targets.some((t) => {
    const lowT = t.toLowerCase();
    const lowV = v.toLowerCase();
    if (operator === 'equals') return lowT === lowV;
    if (operator === 'prefix') return lowT.startsWith(lowV);
    if (operator === 'regex') {
      try {
        return new RegExp(v, 'i').test(t);
      } catch {
        return false;
      }
    }
    return lowT.includes(lowV);
  });
}

function demoRuleMatchesTx(
  tx: TransactionDTO,
  rule: Partial<CategorizationRuleDTO>,
): boolean {
  if (rule.account_id && tx.account_id !== rule.account_id) return false;
  if (rule.amount_direction === 'inflow' && tx.amount_minor <= 0) return false;
  if (rule.amount_direction === 'outflow' && tx.amount_minor >= 0) return false;
  const first = demoClauseMatches(
    tx,
    rule.match_field ?? 'merchant',
    rule.match_operator ?? 'contains',
    rule.match_value ?? '',
  );
  if (rule.match_value_2 && rule.match_field_2 && rule.match_operator_2) {
    const second = demoClauseMatches(tx, rule.match_field_2, rule.match_operator_2, rule.match_value_2);
    return (rule.match_combinator ?? 'AND') === 'OR' ? first || second : first && second;
  }
  return first;
}

function getScopeAccounts(scope: 'household' | 'mine' | 'partner'): AccountDTO[] {
  if (scope === 'mine') {
    return DEMO_ACCOUNTS.filter(
      (a) => a.ownership_scope === 'shared' || a.owner_user_id === ALEX_ID,
    );
  }
  if (scope === 'partner') {
    return DEMO_ACCOUNTS.filter(
      (a) => a.ownership_scope === 'shared' || a.owner_user_id === JORDAN_ID,
    );
  }
  return DEMO_ACCOUNTS;
}

function getScopeTotals(scope: 'household' | 'mine' | 'partner') {
  const accounts = getScopeAccounts(scope);
  const assets = accounts
    .filter((a) => !a.is_liability)
    .reduce((acc, a) => acc + a.current_balance_minor, 0);
  const liabilities = accounts
    .filter((a) => a.is_liability)
    .reduce((acc, a) => acc + a.current_balance_minor, 0);
  const nw = assets - liabilities;
  // ~+0.44% intraday equity move across live holdings
  const dayChange = scope === 'household' ? 842_500 : scope === 'mine' ? 684_000 : 598_500;
  return { accounts, assets, liabilities, nw, dayChange };
}

function buildNetWorthPoints(
  scope: 'household' | 'mine' | 'partner',
  range: string,
): NetWorthPoint[] {
  const { assets, liabilities, nw, dayChange } = getScopeTotals(scope);
  const today = isoDateOffset(0);

  if (range === '1D') {
    const startAssets = assets - dayChange;
    const points: NetWorthPoint[] = [];
    // 79 points from 09:30 to 16:00 every 5 minutes, anchored at start -> exact today nw
    for (let i = 0; i < 79; i += 1) {
      const totalMins = 9 * 60 + 30 + i * 5;
      const hh = String(Math.floor(totalMins / 60)).padStart(2, '0');
      const mm = String(totalMins % 60).padStart(2, '0');
      const progress = i / 78;
      const wave = i === 0 || i === 78 ? 0 : Math.round(Math.sin(progress * Math.PI * 2.5) * dayChange * 0.14);
      const ptAssets =
        i === 78 ? assets : Math.round(startAssets + dayChange * progress + wave);
      const ptNw = ptAssets - liabilities;
      points.push({
        date: `${today}T${hh}:${mm}:00`,
        assets_minor: ptAssets,
        liabilities_minor: liabilities,
        net_worth_minor: ptNw,
        has_stale_accounts: false,
        is_interpolated: false,
        growth_pct_bps: startAssets - liabilities > 0
          ? Math.round(((ptNw - (startAssets - liabilities)) / (startAssets - liabilities)) * 10000)
          : 0,
      });
    }
    return points;
  }

  if (range === '1W') {
    const points: NetWorthPoint[] = [];
    const startNw = nw - 2_650_000;
    const steps = 6 * 4 + 1; // 4-hour intervals across 7 days
    for (let i = 0; i < steps; i += 1) {
      const dayDelta = -6 + Math.floor(i / 4);
      const hour = (i % 4) * 4 + 8;
      const d = isoDateOffset(dayDelta);
      const hh = String(Math.min(hour, 16)).padStart(2, '0');
      const progress = i / (steps - 1);
      const wave = i === 0 || i === steps - 1 ? 0 : Math.round(Math.sin(progress * Math.PI * 3) * 320_000);
      const ptNw = i === steps - 1 ? nw : Math.round(startNw + (nw - startNw) * progress + wave);
      const ptLiab = liabilities + Math.round((1 - progress) * 180_000);
      points.push({
        date: `${d}T${hh}:00:00`,
        assets_minor: ptNw + ptLiab,
        liabilities_minor: ptLiab,
        net_worth_minor: ptNw,
        has_stale_accounts: false,
        is_interpolated: false,
        growth_pct_bps: Math.round(((ptNw - startNw) / startNw) * 10000),
      });
    }
    return points;
  }

  const daysByRange: Record<string, number> = {
    '1M': 30,
    '3M': 90,
    '6M': 180,
    YTD: 330,
    '1Y': 365,
    ALL: 1095,
  };
  const totalDays = daysByRange[range] ?? 90;
  const stepDays = totalDays > 400 ? 15 : totalDays > 120 ? 5 : 1;
  const startFactor = totalDays > 400 ? 0.62 : totalDays > 200 ? 0.84 : totalDays > 60 ? 0.92 : 0.97;
  const startNw = Math.round(nw * startFactor);

  const points: NetWorthPoint[] = [];
  for (let d = -totalDays; d <= 0; d += stepDays) {
    const progress = (d + totalDays) / totalDays;
    const wave = d === -totalDays || d === 0 ? 0 : Math.round(Math.sin(progress * Math.PI * 5) * (nw - startNw) * 0.05);
    const ptNw = d === 0 ? nw : Math.round(startNw + (nw - startNw) * progress + wave);
    const ptLiab = liabilities + Math.round((1 - progress) * (totalDays > 400 ? 4_500_000 : 850_000));
    points.push({
      date: isoDateOffset(d),
      assets_minor: ptNw + ptLiab,
      liabilities_minor: ptLiab,
      net_worth_minor: ptNw,
      has_stale_accounts: false,
      is_interpolated: false,
      growth_pct_bps: Math.round(((ptNw - startNw) / startNw) * 10000),
    });
  }
  if (points[points.length - 1]?.date !== today) {
    points.push({
      date: today,
      assets_minor: assets,
      liabilities_minor: liabilities,
      net_worth_minor: nw,
      has_stale_accounts: false,
      is_interpolated: false,
      growth_pct_bps: Math.round(((nw - startNw) / startNw) * 10000),
    });
  }
  return points;
}

function buildPortfolioSummary(scope: 'household' | 'mine' | 'partner'): PortfolioSummary {
  const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
  const holdings = DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id));
  const totalValue = holdings.reduce((s, h) => s + h.market_value_minor, 0);
  const totalCost = holdings.reduce((s, h) => s + (h.cost_basis_minor ?? 0), 0);
  const totalGain = totalValue - totalCost;
  const gainBps = totalCost > 0 ? Math.round((totalGain / totalCost) * 10000) : 0;

  const accountSummaries = getScopeAccounts(scope)
    .filter((a) => ['investment', 'retirement', 'hsa', '529'].includes(a.account_class))
    .map((a) => {
      const acctHoldings = holdings.filter((h) => h.account_id === a.id);
      const mv = acctHoldings.reduce((s, h) => s + h.market_value_minor, 0);
      const cb = acctHoldings.reduce((s, h) => s + (h.cost_basis_minor ?? 0), 0);
      const ug = mv - cb;
      return {
        account_id: a.id,
        account_name: a.name,
        account_type: a.account_class,
        market_value_minor: mv,
        weight_bps: totalValue > 0 ? Math.round((mv / totalValue) * 10000) : 0,
        holdings_count: acctHoldings.length,
        has_complete_cost_basis: true,
        cost_basis_minor: cb,
        unrealized_gain_minor: ug,
        unrealized_gain_bps: cb > 0 ? Math.round((ug / cb) * 10000) : 0,
      };
    });

  const assetTotals = new Map<string, number>();
  const acctTotals = new Map<string, number>();
  for (const h of holdings) {
    assetTotals.set(h.asset_class, (assetTotals.get(h.asset_class) ?? 0) + h.market_value_minor);
    const ac = h.account_class ?? 'investment';
    acctTotals.set(ac, (acctTotals.get(ac) ?? 0) + h.market_value_minor);
  }

  const assetLabels: Record<string, { label: string; color: string }> = {
    us_equity: { label: 'US Equity', color: '#2563EB' },
    intl_equity: { label: 'International Equity', color: '#0D9488' },
    fixed_income: { label: 'Fixed Income', color: '#6366F1' },
    target_date: { label: '529 / Target Date', color: '#8B5CF6' },
  };
  const acctLabels: Record<string, { label: string; color: string }> = {
    retirement: { label: 'Retirement (401k)', color: '#2563EB' },
    investment: { label: 'Taxable Brokerage', color: '#10B981' },
    '529': { label: '529 Education', color: '#8B5CF6' },
    hsa: { label: 'HSA', color: '#0D9488' },
  };

  const byAsset = [...assetTotals.entries()].map(([key, value_minor]) => ({
    key,
    label: assetLabels[key]?.label ?? key,
    value_minor,
    percentage_bps: totalValue > 0 ? Math.round((value_minor / totalValue) * 10000) : 0,
  }));
  const byAcct = [...acctTotals.entries()].map(([key, value_minor]) => ({
    key,
    label: acctLabels[key]?.label ?? key,
    value_minor,
    percentage_bps: totalValue > 0 ? Math.round((value_minor / totalValue) * 10000) : 0,
  }));

  return {
    scope,
    total_value_minor: totalValue,
    total_cost_basis_minor: totalCost,
    unrealized_gain_minor: totalGain,
    unrealized_gain_bps: gainBps,
    has_complete_cost_basis: true,
    account_summaries: accountSummaries,
    quote_as_of: new Date().toISOString(),
    has_stale_quotes: false,
    by_asset_class: byAsset,
    by_account_class: byAcct,
    allocation_by_asset_type: byAsset.map((b) => ({
      key: b.key,
      label: b.label ?? b.key,
      value_minor: b.value_minor,
      pct_bps: b.percentage_bps,
      color: assetLabels[b.key]?.color ?? '#64748B',
    })),
    allocation_by_account_type: byAcct.map((b) => ({
      key: b.key,
      label: b.label ?? b.key,
      value_minor: b.value_minor,
      pct_bps: b.percentage_bps,
      color: acctLabels[b.key]?.color ?? '#64748B',
    })),
  };
}

function buildCashflowSummary(month: string, months: number, source: string): CashflowSummary {
  const scale = Math.max(1, months);
  const income = 2_340_000 * scale;
  const expense = -1_380_000 * scale;
  const net = income + expense;
  const retainedChecking = 340_000 * scale;
  const brokerageInvest = 420_000 * scale;
  const edu529 = 200_000 * scale;

  return {
    month,
    period_start: `${month}-01`,
    period_end: `${month}-28`,
    include_transfers: false,
    data_source: source === 'plan' ? 'plan' : 'actuals',
    income_minor: income,
    expense_minor: expense,
    net_cashflow_minor: net,
    income_total_minor: income,
    expense_total_minor: expense,
    savings_rate_bps: Math.round((net / income) * 10000),
    by_category: [
      { category_id: 'cat-salary', category_name: 'Salary & Payroll', group_type: 'income', amount_minor: 2_280_000 * scale },
      { category_id: 'cat-dividends', category_name: 'Dividends & Interest', group_type: 'income', amount_minor: 60_000 * scale },
      { category_id: 'cat-housing', category_name: 'Housing & Mortgage', group_type: 'expense', amount_minor: -420_000 * scale },
      { category_id: 'cat-childcare', category_name: 'Childcare & Education', group_type: 'expense', amount_minor: -220_000 * scale },
      { category_id: 'cat-groceries', category_name: 'Groceries & Dining', group_type: 'expense', amount_minor: -215_000 * scale },
      { category_id: 'cat-travel', category_name: 'Travel & Lifestyle', group_type: 'expense', amount_minor: -195_000 * scale },
      { category_id: 'cat-healthcare', category_name: 'Healthcare & Insurance', group_type: 'expense', amount_minor: -190_000 * scale },
      { category_id: 'cat-utilities', category_name: 'Utilities & Auto', group_type: 'expense', amount_minor: -140_000 * scale },
    ],
    sankey_nodes: [
      { id: 'src-alex', label: 'Northstar Payroll (Alex)', level: 0, kind: 'income', amount_minor: 1_320_000 * scale, color: '#10B981' },
      { id: 'src-jordan', label: 'Redwood Bio Payroll (Jordan)', level: 0, kind: 'income', amount_minor: 960_000 * scale, color: '#0D9488' },
      { id: 'src-div', label: 'Dividends & Interest', level: 0, kind: 'income', amount_minor: 60_000 * scale, color: '#3B82F6' },
      { id: 'hub-income', label: 'Total Household Cashflow', level: 1, kind: 'income', amount_minor: income, color: '#2563EB' },
      { id: 'exp-housing', label: 'Housing & Mortgage', level: 2, kind: 'expense', amount_minor: 420_000 * scale, color: '#F59E0B' },
      { id: 'exp-childcare', label: 'Childcare & Education', level: 2, kind: 'expense', amount_minor: 220_000 * scale, color: '#F97316' },
      { id: 'exp-groceries', label: 'Groceries & Dining', level: 2, kind: 'expense', amount_minor: 215_000 * scale, color: '#EF4444' },
      { id: 'exp-travel', label: 'Travel & Lifestyle', level: 2, kind: 'expense', amount_minor: 195_000 * scale, color: '#EC4899' },
      { id: 'exp-health', label: 'Healthcare & Insurance', level: 2, kind: 'expense', amount_minor: 190_000 * scale, color: '#A855F7' },
      { id: 'exp-util', label: 'Utilities & Auto', level: 2, kind: 'expense', amount_minor: 140_000 * scale, color: '#64748B' },
      { id: 'sav-schwab', label: 'Schwab Brokerage Investing', level: 2, kind: 'savings', amount_minor: brokerageInvest, color: '#10B981' },
      { id: 'sav-529', label: 'my529 College Savings', level: 2, kind: 'savings', amount_minor: edu529, color: '#8B5CF6' },
      { id: 'sav-checking', label: 'Chase Sapphire Checking (Retained)', level: 2, kind: 'savings', amount_minor: retainedChecking, color: '#0EA5E9' },
    ],
    sankey_links: [
      { source: 'src-alex', target: 'hub-income', amount_minor: 1_320_000 * scale, flow_type: 'income' },
      { source: 'src-jordan', target: 'hub-income', amount_minor: 960_000 * scale, flow_type: 'income' },
      { source: 'src-div', target: 'hub-income', amount_minor: 60_000 * scale, flow_type: 'income' },
      { source: 'hub-income', target: 'exp-housing', amount_minor: 420_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'exp-childcare', amount_minor: 220_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'exp-groceries', amount_minor: 215_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'exp-travel', amount_minor: 195_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'exp-health', amount_minor: 190_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'exp-util', amount_minor: 140_000 * scale, flow_type: 'expense' },
      { source: 'hub-income', target: 'sav-schwab', amount_minor: brokerageInvest, flow_type: 'investment' },
      { source: 'hub-income', target: 'sav-529', amount_minor: edu529, flow_type: 'investment' },
      { source: 'hub-income', target: 'sav-checking', amount_minor: retainedChecking, flow_type: 'retained' },
    ],
    account_flow_nodes: [
      { id: 'af-src-alex', label: 'Northstar Payroll', level: 0, kind: 'income', amount_minor: 1_320_000 * scale, color: '#10B981', pct_of_income_bps: 5641 },
      { id: 'af-src-jordan', label: 'Redwood Bio Payroll', level: 0, kind: 'income', amount_minor: 960_000 * scale, color: '#0D9488', pct_of_income_bps: 4103 },
      { id: 'af-src-div', label: 'Dividends & Interest', level: 0, kind: 'income', amount_minor: 60_000 * scale, color: '#3B82F6', pct_of_income_bps: 256 },
      { id: 'af-acc-checking', label: 'Chase Sapphire Checking', level: 1, kind: 'account', amount_minor: income, color: '#2563EB', pct_of_income_bps: 10000, account_id: 'demo-acc-checking' },
      { id: 'af-acc-cc', label: 'Chase Sapphire Reserve', level: 2, kind: 'account', amount_minor: 520_000 * scale, color: '#F59E0B', pct_of_income_bps: 2222, account_id: 'demo-acc-cc' },
      { id: 'af-acc-mortgage', label: 'Stanford FCU Home Mortgage', level: 2, kind: 'account', amount_minor: 420_000 * scale, color: '#F97316', pct_of_income_bps: 1795, account_id: 'demo-acc-mortgage' },
      { id: 'af-exp-direct', label: 'Direct Bills & Living Spend', level: 2, kind: 'expense', amount_minor: 440_000 * scale, color: '#64748B', pct_of_income_bps: 1880 },
      { id: 'af-acc-schwab', label: 'Schwab Joint Brokerage', level: 2, kind: 'account', amount_minor: brokerageInvest, color: '#10B981', pct_of_income_bps: 1795, account_id: 'demo-acc-taxable' },
      { id: 'af-acc-529', label: 'my529 College Savings', level: 2, kind: 'account', amount_minor: edu529, color: '#8B5CF6', pct_of_income_bps: 855, account_id: 'demo-acc-529' },
      { id: 'af-acc-checking-retained', label: 'Chase Checking (Retained Cash)', level: 2, kind: 'account', amount_minor: retainedChecking, color: '#0EA5E9', pct_of_income_bps: 1453, account_id: 'demo-acc-checking' },
    ],
    account_flow_links: [
      { source: 'af-src-alex', target: 'af-acc-checking', amount_minor: 1_320_000 * scale, flow_type: 'income' },
      { source: 'af-src-jordan', target: 'af-acc-checking', amount_minor: 960_000 * scale, flow_type: 'income' },
      { source: 'af-src-div', target: 'af-acc-checking', amount_minor: 60_000 * scale, flow_type: 'income' },
      { source: 'af-acc-checking', target: 'af-acc-cc', amount_minor: 520_000 * scale, flow_type: 'own_transfer' },
      { source: 'af-acc-checking', target: 'af-acc-mortgage', amount_minor: 420_000 * scale, flow_type: 'external_payment' },
      { source: 'af-acc-checking', target: 'af-exp-direct', amount_minor: 440_000 * scale, flow_type: 'external_payment' },
      { source: 'af-acc-checking', target: 'af-acc-schwab', amount_minor: brokerageInvest, flow_type: 'investment' },
      { source: 'af-acc-checking', target: 'af-acc-529', amount_minor: edu529, flow_type: 'own_transfer' },
      { source: 'af-acc-checking', target: 'af-acc-checking-retained', amount_minor: retainedChecking, flow_type: 'retained' },
    ],
  };
}

function buildTaxEstimate(taxYear: number): TaxEstimateResponse {
  const is2025 = taxYear === 2025;
  const profile = demoTaxProfiles[taxYear] ?? demoTaxProfiles[2026]!;
  const fsOpt = findFilingStatusOption(profile.filing_status);
  const stOpt = findTaxStateOption(profile.state);
  const isNonUs = fsOpt.code === 'non_us';
  const hasStateTax = stOpt.tax_type !== 'none' && !isNonUs;

  if (is2025 && profile.filing_status === 'mfj' && profile.state === 'CA') {
    return {
      status: 'ready',
      missing: [],
      tax_year: 2025,
      tax_regime: 'us',
      filing_status: 'mfj',
      filing_status_label: fsOpt.label,
      filing_status_short: fsOpt.short_label,
      state_code: 'CA',
      state_name: 'California',
      state_agency: 'CA FTB',
      state_tax_type: 'progressive',
      hsa_state_nonconforming: true,
      state: {
        label: 'California FTB',
        state_code: 'CA',
        agency: 'CA FTB',
        tax_type: 'progressive',
        period_label: '2025 Filed Return',
        taxable_income_minor: 38_920_000,
        estimated_tax_minor: 3_410_000,
        taxes_paid_minor: 3_250_000,
        effective_rate_bps: 809,
        balance_due_minor: 160_000,
        next_due_date: '2026-04-15',
      },
      federal: {
        label: 'Federal IRS (Form 1040)',
        period_label: '2025 Filed Return',
        taxable_income_minor: 38_530_000,
        estimated_tax_minor: 7_980_000,
        taxes_paid_minor: 8_340_000,
        effective_rate_bps: 1893,
        balance_due_minor: -360_000,
        next_due_date: '2026-04-15',
      },
      annualized_gross_minor: 42_150_000,
      pretax_deductions_minor: 5_115_000,
      agi_minor: 42_150_000,
      fed_taxable_income_minor: 38_530_000,
      state_taxable_income_minor: 38_920_000,
      ca_taxable_income_minor: 38_920_000,
      fed_liability_minor: 7_980_000,
      state_liability_minor: 3_410_000,
      ca_liability_minor: 3_410_000,
      total_liability_minor: 11_390_000,
      projected_fed_withheld_minor: 8_340_000,
      projected_state_withheld_minor: 3_250_000,
      projected_ca_withheld_minor: 3_250_000,
      projected_total_withheld_minor: 11_590_000,
      net_balance_due_minor: -200_000,
      safe_harbor_target_minor: 12_529_000,
      safe_harbor_gap_minor: 939_000,
      quarterly_schedule: [],
      filed_return: FILED_RETURN_2025,
    };
  }

  const stateLiab = !hasStateTax
    ? 0
    : stOpt.code === 'CA'
      ? 3_560_000
      : stOpt.tax_type === 'flat'
        ? 1_850_000
        : 2_650_000;
  const fedLiab = isNonUs
    ? 0
    : fsOpt.code === 'single' || fsOpt.code === 'mfs'
      ? 9_920_000
      : fsOpt.code === 'hoh'
        ? 9_120_000
        : 8_240_000;
  const totalLiab = fedLiab + stateLiab;
  const stateWithheld = hasStateTax ? 3_500_000 + profile.quarterly_payments_made_minor : profile.quarterly_payments_made_minor;
  const fedWithheld = isNonUs ? 0 : 8_150_000;

  return {
    status: 'ok',
    tax_year: taxYear,
    tax_regime: isNonUs ? 'non_us' : 'us',
    filing_status: fsOpt.code,
    filing_status_label: fsOpt.label,
    filing_status_short: fsOpt.short_label,
    state_code: stOpt.code,
    state_name: stOpt.name,
    state_agency: stOpt.agency,
    state_tax_type: stOpt.tax_type,
    hsa_state_nonconforming: !stOpt.hsa_conforms && !isNonUs,
    state: {
      label: stOpt.name,
      state_code: stOpt.code,
      agency: stOpt.agency,
      tax_type: stOpt.tax_type,
      period_label: `Jan ${taxYear} - Dec ${taxYear}`,
      taxable_income_minor: hasStateTax ? 40_100_000 : 0,
      estimated_tax_minor: stateLiab,
      taxes_paid_minor: stateWithheld,
      effective_rate_bps: hasStateTax ? Math.round((stateLiab / 40_100_000) * 10000) : 0,
      balance_due_minor: Math.max(0, stateLiab - stateWithheld),
      next_due_date: `${taxYear + 1}-01-15`,
    },
    federal: {
      label: isNonUs ? 'Non-US (Exempt)' : 'Federal IRS (Form 1040)',
      period_label: `Jan ${taxYear} - Dec ${taxYear}`,
      taxable_income_minor: isNonUs ? 0 : 39_680_000,
      estimated_tax_minor: fedLiab,
      taxes_paid_minor: fedWithheld,
      effective_rate_bps: isNonUs ? 0 : Math.round((fedLiab / 39_680_000) * 10000),
      balance_due_minor: Math.max(0, fedLiab - fedWithheld),
      next_due_date: `${taxYear + 1}-01-15`,
    },
    annualized_gross_minor: 43_000_000,
    pretax_deductions_minor: 5_115_000,
    agi_minor: 43_000_000 + profile.other_income_minor,
    fed_taxable_income_minor: isNonUs ? 0 : 39_680_000,
    state_taxable_income_minor: hasStateTax ? 40_100_000 : 0,
    ca_taxable_income_minor: hasStateTax ? 40_100_000 : 0,
    fed_liability_minor: fedLiab,
    state_liability_minor: stateLiab,
    ca_liability_minor: stateLiab,
    total_liability_minor: totalLiab,
    projected_fed_withheld_minor: fedWithheld,
    projected_state_withheld_minor: stateWithheld,
    projected_ca_withheld_minor: stateWithheld,
    projected_total_withheld_minor: fedWithheld + stateWithheld,
    net_balance_due_minor: Math.max(0, totalLiab - (fedWithheld + stateWithheld)),
    safe_harbor_target_minor: Math.round(totalLiab * 0.9),
    safe_harbor_gap_minor: Math.max(0, Math.round(totalLiab * 0.9) - (fedWithheld + stateWithheld)),
    quarterly_schedule: [
      {
        quarter: 'Q4',
        due_date: `${taxYear + 1}-01-15`,
        recommended_payment_minor: Math.max(0, Math.round(totalLiab * 0.9) - (fedWithheld + stateWithheld)),
      },
    ],
    ss_liability_minor: isNonUs ? 0 : 2_083_200,
    medicare_liability_minor: isNonUs ? 0 : 623_500,
    additional_medicare_minor: isNonUs ? 0 : 162_000,
    employer_401k_match_minor: 1_700_000,
    fica_total_withheld_minor: isNonUs ? 0 : 2_868_700,
    fica_total_liability_minor: isNonUs ? 0 : 2_868_700,
    filed_return: null,
  };
}

function buildChecklistResponse(memberId?: string | null): ChecklistResponse {
  const filtered = memberId
    ? demoChecklistItems.filter((i) => i.member_id === memberId)
    : demoChecklistItems;
  const completedCount = filtered.filter((i) => i.status === 'completed').length;
  const totalCount = filtered.length;
  const pendingCount = filtered.filter((i) => i.status === 'pending').length;
  const members = DEMO_USERS.map((u) => {
    const mine = demoChecklistItems.filter((i) => i.member_id === u.id);
    const done = mine.filter((i) => i.status === 'completed').length;
    return {
      user_id: u.id,
      display_name: u.display_name,
      avatar_color: u.avatar_color ?? null,
      completed_count: done,
      total_count: mine.length,
      pending_count: mine.filter((i) => i.status === 'pending').length,
      completion_bps: mine.length > 0 ? Math.round((done / mine.length) * 10000) : 0,
    };
  });
  return {
    member_id: memberId ?? null,
    completed_count: completedCount,
    total_count: totalCount,
    pending_count: pendingCount,
    completion_bps: totalCount > 0 ? Math.round((completedCount / totalCount) * 10000) : 0,
    members,
    items: filtered,
    tasks: filtered,
  };
}

function buildCreditSummary(scope: 'household' | 'mine' | 'partner'): CreditSummaryResponse {
  const scores = [
    {
      id: 'demo-cs-exp',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      score: 808,
      score_model: 'FICO Score 8',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
    {
      id: 'demo-cs-eqx',
      user_id: ALEX_ID,
      bureau: 'equifax' as const,
      score: 799,
      score_model: 'FICO Score 8',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
    {
      id: 'demo-cs-tu',
      user_id: ALEX_ID,
      bureau: 'transunion' as const,
      score: 805,
      score_model: 'VantageScore 3.0',
      as_of_date: isoDateOffset(-4),
      utilization_bps: 640,
      on_time_payment_bps: 10000,
      derogatory_marks: 0,
      hard_inquiries: 1,
    },
  ];
  const tradelines = [
    {
      id: 'demo-tl-csr',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      creditor_name: 'CHASE BANK',
      account_type: 'Revolving Credit Card',
      last4: '3099',
      reported_balance_minor: 320_000,
      credit_limit_minor: 5_000_000,
      status: 'open',
      opened_date: '2019-03-14',
      linked_account_id: 'demo-acc-cc',
      linked_account_name: 'Chase Sapphire Reserve',
      dismissed_as_duplicate: false,
    },
    {
      id: 'demo-tl-mtg',
      user_id: ALEX_ID,
      bureau: 'experian' as const,
      creditor_name: 'STANFORD FCU MORTGAGE',
      account_type: 'Mortgage',
      last4: '1180',
      reported_balance_minor: 42_500_000,
      credit_limit_minor: 52_000_000,
      status: 'open',
      opened_date: '2021-06-01',
      linked_account_id: 'demo-acc-mortgage',
      linked_account_name: 'Stanford FCU Home Mortgage',
      dismissed_as_duplicate: false,
    },
  ];

  return {
    scope,
    composite_score: 804,
    latest_scores: {
      experian: scores[0] ?? null,
      equifax: scores[1] ?? null,
      transunion: scores[2] ?? null,
    },
    scores,
    score_history: scores,
    accounts: tradelines,
    tradelines,
    unlinked_count: 0,
  };
}

function buildForecastResponse(scope: 'household' | 'mine' | 'partner'): ForecastResponse {
  const { nw } = getScopeTotals(scope);
  const baseYear = new Date().getFullYear();
  const points = [];
  let nominal = nw;
  for (let i = 0; i <= 25; i += 1) {
    const year = baseYear + i;
    const real = Math.round(nominal / Math.pow(1.028, i));
    points.push({
      year,
      partner_ages: [
        { name: 'Alex Chen', age: 36 + i },
        { name: 'Jordan Chen', age: 35 + i },
      ],
      dependent_ages: [{ name: 'Sam Chen', age: 5 + i }],
      nominal_net_worth_minor: Math.round(nominal),
      real_net_worth_minor: real,
      milestones_hit:
        year === baseYear + 13
          ? [
              {
                id: 'demo-ms-college',
                title: 'College 529 Funded',
                category: 'education',
                target_amount_minor: 22_000_000,
                impact_minor: 22_000_000,
                funded: true,
                gap_minor: 0,
              },
            ]
          : [],
    });
    nominal = nominal * 1.07 + 11_520_000;
  }
  const last = points[points.length - 1]!;
  return {
    status: 'ok',
    scope,
    base_year: baseYear,
    horizon_years: 25,
    inflation_bps: 280,
    starting_net_worth_minor: nw,
    ending_nominal_net_worth_minor: last.nominal_net_worth_minor,
    ending_real_net_worth_minor: last.real_net_worth_minor,
    points,
    assumptions_summary: {
      use_cashflow_savings: true,
      cashflow_scenario: 'typical',
      effective_monthly_savings_minor: 960_000,
      cashflow_monthly_savings_low_minor: 720_000,
      cashflow_monthly_savings_typical_minor: 960_000,
      cashflow_monthly_savings_high_minor: 1_180_000,
      use_unified_return: true,
      unified_return_bps: 700,
      inflation_bps: 280,
      horizon_years: 25,
    },
    us_benchmark: {
      age_bracket: '35-39',
      p50_minor: 14_200_000,
      p75_minor: 48_000_000,
      p90_minor: 135_000_000,
      p95_minor: 245_000_000,
      p99_minor: 720_000_000,
      current_percentile: 93,
      projected_percentile: 97,
      summary_label: 'Top 7% for age 35-39 (Fed SCF)',
      source: 'Federal Reserve SCF',
    },
    milestones_summary: [
      {
        id: 'demo-ms-college',
        title: 'College 529 Funded',
        category: 'education',
        target_year: baseYear + 13,
        target_amount_minor: 22_000_000,
        impact_minor: 22_000_000,
        linked_person_name: 'Sam Chen',
        progress_bps: 2045,
        years_remaining: 13,
        projected_hit_year: baseYear + 11,
        years_ahead_or_behind: 2,
        extra_monthly_needed_minor: 0,
        funded: true,
        gap_minor: 0,
      },
      {
        id: 'demo-ms-fi',
        title: 'Financial Independence Target',
        category: 'retirement',
        target_year: baseYear + 22,
        target_amount_minor: 480_000_000,
        impact_minor: 0,
        linked_person_name: null,
        progress_bps: 4093,
        years_remaining: 22,
        projected_hit_year: baseYear + 19,
        years_ahead_or_behind: 3,
        extra_monthly_needed_minor: 0,
        funded: true,
        gap_minor: 0,
      },
    ],
  };
}

const DEMO_EGRESS_ALLOWLIST = [
  '*.plaid.com',
  'query1.finance.yahoo.com',
  'query2.finance.yahoo.com',
  'fc.yahoo.com',
  'stooq.com',
  'api.coingecko.com',
  '127.0.0.1',
  'localhost',
];

let demoBackupDir = '~/FinData/backups';
let demoVaultBackups: VaultBackupEntry[] = [
  {
    filename: 'fin-vault-2026-11-28T20-00-00Z.finbackup',
    path: '~/FinData/backups/fin-vault-2026-11-28T20-00-00Z.finbackup',
    created_at: new Date(Date.now() - 86_400_000).toISOString(),
    size_bytes: 1_245_184,
    db_sha256: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    app_version: '3.0.0',
    encrypted_verified: true,
  },
];

let demoStrictOfflineMode = false;
let demoEgressLogs: EgressLogEntry[] = [
  {
    timestamp: new Date(Date.now() - 120_000).toISOString(),
    host: 'stooq.com',
    provider: 'stooq',
    method: 'GET',
    status_code: 200,
    allowed: true,
    blocked_reason: null,
    bytes_received: 642,
  },
  {
    timestamp: new Date(Date.now() - 300_000).toISOString(),
    host: 'query1.finance.yahoo.com',
    provider: 'yfinance',
    method: 'GET',
    status_code: 200,
    allowed: true,
    blocked_reason: null,
    bytes_received: 1840,
  },
  {
    timestamp: new Date(Date.now() - 1_800_000).toISOString(),
    host: 'production.plaid.com',
    provider: 'plaid',
    method: 'POST',
    status_code: 200,
    allowed: true,
    blocked_reason: null,
    bytes_received: 3120,
  },
];

export async function handleDemoApiRequest(
  path: string,
  options?: {
    method?: string;
    body?: unknown;
    formData?: FormData;
  },
): Promise<unknown> {
  const method = (options?.method ?? 'GET').toUpperCase();
  const parsedUrl = new URL(path, 'http://demo.local');
  const pathname = parsedUrl.pathname;
  const params = parsedUrl.searchParams;
  const scopeParam = (params.get('scope') ?? 'household') as 'household' | 'mine' | 'partner';
  const scope = ['household', 'mine', 'partner'].includes(scopeParam) ? scopeParam : 'household';

  if (pathname === '/api/v1/health') {
    const res: HealthResponse = {
      status: 'ok',
      version: '2.28.0',
      vault_initialized: true,
      vault_unlocked: true,
      deployment_mode: 'demo',
    };
    return res;
  }

  if (pathname === '/api/v1/auth/csrf') {
    return { csrf_token: 'demo-csrf-token' };
  }

  if (pathname === '/api/v1/auth/me') {
    const res: AuthMeResponse = {
      user: DEMO_USERS[0]!,
      household: DEMO_HOUSEHOLD,
      idle_timeout_seconds: 900,
    };
    return res;
  }

  if (pathname === '/api/v1/vault/lock') {
    return { status: 'locked' };
  }

  if (pathname === '/api/v1/vault/users') {
    return {
      users: DEMO_USERS.map((u) => ({
        id: u.id,
        display_name: u.display_name,
        role: u.role,
        avatar_color: u.avatar_color ?? null,
      })),
    };
  }

  if (pathname === '/api/v1/household/tax-defaults' && method === 'PATCH') {
    const body = (options?.body as { default_filing_status?: string; default_tax_state?: string }) ?? {};
    if (body.default_filing_status) {
      DEMO_HOUSEHOLD.default_filing_status = body.default_filing_status;
      if (demoTaxProfiles[2026]) demoTaxProfiles[2026].filing_status = body.default_filing_status;
    }
    if (body.default_tax_state) {
      DEMO_HOUSEHOLD.default_tax_state = body.default_tax_state;
      if (demoTaxProfiles[2026]) demoTaxProfiles[2026].state = body.default_tax_state;
    }
    return { household: DEMO_HOUSEHOLD };
  }

  if (pathname === '/api/v1/household/summary') {
    const res: HouseholdSummaryResponse = {
      household: DEMO_HOUSEHOLD,
      active_user_id: ALEX_ID,
      members: [
        {
          id: ALEX_ID,
          display_name: 'Alex Chen',
          email: 'alex@demo.fin.local',
          role: 'primary',
          birth_year: 1990,
          age: 36,
          avatar_color: '#2563EB',
          employment_status: 'employed',
          employer_name: 'Northstar Systems',
          job_title: 'Staff Engineer',
          annual_compensation_minor: 24_500_000,
          target_retirement_age: 58,
        },
        {
          id: JORDAN_ID,
          display_name: 'Jordan Chen',
          email: 'jordan@demo.fin.local',
          role: 'partner',
          birth_year: 1991,
          age: 35,
          avatar_color: '#0D9488',
          employment_status: 'employed',
          employer_name: 'Redwood Bio',
          job_title: 'Product Lead',
          annual_compensation_minor: 18_500_000,
          target_retirement_age: 58,
        },
      ],
      policy: { default_visibility: 'household', joint_in_individual_views: 'include' },
    };
    return res;
  }

  if (pathname === '/api/v1/household/demographics') {
    return {
      household_id: HOUSEHOLD_ID,
      partner_ages: [
        { user_id: ALEX_ID, display_name: 'Alex Chen', birth_year: 1990, age: 36 },
        { user_id: JORDAN_ID, display_name: 'Jordan Chen', birth_year: 1991, age: 35 },
      ],
      dependents: [{ id: 'demo-dep-1', name: 'Sam Chen', birth_year: 2021, age: 5, relationship: 'child' }],
    };
  }

  if (pathname === '/api/v1/net-worth/summary') {
    const { accounts, assets, liabilities, nw } = getScopeTotals(scope);
    return {
      scope,
      currency: 'USD',
      assets_minor: assets,
      liabilities_minor: liabilities,
      net_worth_minor: nw,
      delta_30d_minor: 4_820_000,
      as_of: new Date().toISOString(),
      account_count: accounts.length,
      has_multi_currency: false,
      currency_breakdowns: [
        {
          currency: 'USD',
          assets_minor: assets,
          liabilities_minor: liabilities,
          net_worth_minor: nw,
          account_count: accounts.length,
        },
      ],
      crash_anomalies: [],
    };
  }

  if (pathname === '/api/v1/net-worth/realtime' || pathname === '/api/v1/net-worth/refresh-live') {
    const { accounts, assets, liabilities, nw, dayChange } = getScopeTotals(scope);
    return {
      scope,
      currency: 'USD',
      net_worth_minor: nw,
      assets_minor: assets,
      liabilities_minor: liabilities,
      day_change_minor: dayChange,
      day_change_bps: nw > 0 ? Math.round((dayChange / nw) * 10000) : 0,
      live_priced_count: 4,
      untracked_accounts: [],
      crash_anomalies: [],
      accounts: accounts.map((a) => ({
        account_id: a.id,
        name: a.name,
        account_class: a.account_class,
        pricing_mode: ['investment', 'retirement', 'hsa'].includes(a.account_class)
          ? 'live_holdings'
          : 'cash_or_liability',
        value_minor: a.current_balance_minor,
        day_change_minor: ['investment', 'retirement', 'hsa'].includes(a.account_class) ? 140_000 : 0,
        day_change_bps: ['investment', 'retirement', 'hsa'].includes(a.account_class) ? 45 : 0,
      })),
      as_of: new Date().toISOString(),
    };
  }

  if (pathname === '/api/v1/net-worth/history') {
    const range = params.get('range') ?? '3M';
    const includeProjection = params.get('include_projection') === 'true';
    const points = buildNetWorthPoints(scope, range);
    const first = points[0]!;
    const last = points[points.length - 1]!;
    const periodChange = last.net_worth_minor - first.net_worth_minor;
    const periodBps =
      first.net_worth_minor > 0 ? Math.round((periodChange / first.net_worth_minor) * 10000) : 0;
    const res: NetWorthHistoryResponse = {
      scope,
      range,
      current_net_worth_minor: last.net_worth_minor,
      period_start_net_worth_minor: first.net_worth_minor,
      period_change_minor: periodChange,
      period_change_bps: periodBps,
      cagr_bps: range === 'ALL' ? 1480 : 1240,
      wealth_start_date: '2021-06-01',
      starting_net_worth_minor: 52_000_000,
      since_start_cagr_bps: 1840,
      yoy_growth: [
        { year: 2024, ending_net_worth_minor: 142_000_000, yoy_change_minor: 28_500_000, yoy_change_bps: 2511 },
        { year: 2025, ending_net_worth_minor: 171_400_000, yoy_change_minor: 29_400_000, yoy_change_bps: 2070 },
        { year: 2026, ending_net_worth_minor: last.net_worth_minor, yoy_change_minor: last.net_worth_minor - 171_400_000, yoy_change_bps: 1463 },
      ],
      custom_snapshots: [],
      points,
      ...(includeProjection
        ? {
            projected_points: [1, 2, 3].map((yr) => ({
              date: `${new Date().getFullYear() + yr}-12-31`,
              assets_minor: Math.round(last.assets_minor * Math.pow(1.07, yr)),
              liabilities_minor: Math.max(0, last.liabilities_minor - yr * 1_900_000),
              net_worth_minor: Math.round(last.net_worth_minor * Math.pow(1.07, yr) + yr * 8_500_000),
              has_stale_accounts: false,
              is_projected: true,
            })),
          }
        : {}),
    };
    return res;
  }

  if (pathname === '/api/v1/net-worth/breakdown') {
    const reqDate = params.get('date') ?? isoDateOffset(0);
    const { accounts, assets, liabilities, nw, dayChange } = getScopeTotals(scope);
    const isIntraday = reqDate.includes('T');
    // Match point ratio so daily & intraday dates reflect smooth history
    const scaleFactor = reqDate.startsWith(isoDateOffset(0))
      ? isIntraday
        ? (nw - Math.round(dayChange * 0.4)) / nw
        : 1
      : 0.96;
    const breakdownAccounts = accounts.map((a) => {
      const todayBal = a.current_balance_minor;
      const bal = reqDate === isoDateOffset(0) ? todayBal : Math.round(todayBal * scaleFactor);
      return {
        account_id: a.id,
        account_name: a.name,
        institution_id: a.institution_id,
        account_class: a.account_class,
        is_liability: a.is_liability,
        balance_minor: bal,
        today_balance_minor: todayBal,
        delta_vs_today_minor: bal - todayBal,
        source: isIntraday ? 'intraday_interpolated' : 'daily_snapshot',
        snapshot_id: null,
        statement_id: null,
      };
    });
    const ptAssets = breakdownAccounts
      .filter((a) => !a.is_liability)
      .reduce((s, a) => s + a.balance_minor, 0);
    const ptLiab = breakdownAccounts
      .filter((a) => a.is_liability)
      .reduce((s, a) => s + a.balance_minor, 0);
    const ptNw = ptAssets - ptLiab;
    const res: NetWorthBreakdownResponse = {
      date: reqDate,
      scope,
      assets_minor: ptAssets,
      liabilities_minor: ptLiab,
      net_worth_minor: ptNw,
      today_net_worth_minor: nw,
      delta_vs_today_minor: ptNw - nw,
      custom_snapshot: null,
      accounts: breakdownAccounts,
    };
    return res;
  }

  if (pathname === '/api/v1/accounts') {
    return { scope, accounts: getScopeAccounts(scope) };
  }

  if (pathname === '/api/v1/accounts/joint-candidates') {
    return { candidates: [] };
  }

  if (pathname.startsWith('/api/v1/accounts/') && pathname.endsWith('/amortization')) {
    const acctId = decodeURIComponent(pathname.split('/')[4] ?? 'demo-acc-mortgage');
    const acct = DEMO_ACCOUNTS.find((a) => a.id === acctId) ?? DEMO_ACCOUNTS.find((a) => a.is_liability) ?? DEMO_ACCOUNTS[0]!;
    const aprBps = Number(params.get('apr_bps') ?? String(acct.liability_detail?.apr_bps ?? 625));
    const termMonths = Number(params.get('term_months') ?? '360');
    const extraMinor = Number(params.get('extra_monthly_minor') ?? '0');
    return computeDemoLoanAmortization(
      acct.id,
      Math.abs(acct.current_balance_minor),
      Number.isFinite(aprBps) ? aprBps : 625,
      Number.isFinite(termMonths) && termMonths > 0 ? termMonths : 360,
      Number.isFinite(extraMinor) && extraMinor >= 0 ? extraMinor : 0,
    );
  }

  if (pathname.startsWith('/api/v1/accounts/') && pathname.endsWith('/snapshots')) {
    const acctId = pathname.split('/')[4] ?? 'demo-acc-checking';
    const acct = DEMO_ACCOUNTS.find((a) => a.id === acctId) ?? DEMO_ACCOUNTS[0]!;
    return {
      account_id: acct.id,
      account_name: acct.name,
      snapshots: [
        { id: 'demo-snap-1', snapshot_date: isoDateOffset(-30), balance_minor: Math.round(acct.current_balance_minor * 0.96), source: 'plaid_sync' },
        { id: 'demo-snap-2', snapshot_date: isoDateOffset(0), balance_minor: acct.current_balance_minor, source: 'plaid_sync' },
      ],
    };
  }

  if (pathname === '/api/v1/connections') {
    const connections: ConnectionDTO[] = [
      { id: 'demo-conn-chase', institution_id: 'chase', connector_type: 'plaid', display_name: 'Chase', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
      { id: 'demo-conn-sfcu', institution_id: 'stanford_fcu', connector_type: 'plaid', display_name: 'Stanford FCU', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
      { id: 'demo-conn-schwab', institution_id: 'schwab', connector_type: 'plaid', display_name: 'Charles Schwab', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 1 },
      { id: 'demo-conn-vanguard', institution_id: 'vanguard', connector_type: 'plaid', display_name: 'Vanguard', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
    ];
    return { connections };
  }

  if (pathname === '/api/v1/connectors/catalog') {
    return {
      institutions: [
        { institution_id: 'chase', display_name: 'Chase', monogram_key: 'chase', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload CSV/PDF.' },
        { institution_id: 'schwab', display_name: 'Charles Schwab', monogram_key: 'schwab', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload brokerage PDF.' },
        { institution_id: 'vanguard', display_name: 'Vanguard', monogram_key: 'vanguard', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload 401(k) statement.' },
      ],
    };
  }

  if (pathname === '/api/v1/plaid/config') {
    return { configured: false, env: 'sandbox', item_count: 4, max_trial_items: 10 };
  }

  if (pathname === '/api/v1/inbox/config') {
    return { enabled: false, watch_dir: '~/FinInbox', last_scanned_at: null };
  }

  if (pathname === '/api/v1/inbox/pending') {
    return { items: [] };
  }

  if (pathname === '/api/v1/portfolio/summary') {
    return buildPortfolioSummary(scope);
  }

  if (pathname === '/api/v1/portfolio/holdings') {
    const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    return { holdings: DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id)) };
  }

  if (pathname === '/api/v1/portfolio/performance') {
    const summary = buildPortfolioSummary(scope);
    const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    const holdings = DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id));
    const movers = holdings
      .map((h) => ({
        symbol: h.symbol,
        name: h.name,
        market_value_minor: h.market_value_minor,
        unrealized_gain_minor: h.unrealized_gain_minor,
        unrealized_gain_bps: h.unrealized_gain_bps ?? 0,
      }))
      .sort((a, b) => (b.unrealized_gain_bps ?? 0) - (a.unrealized_gain_bps ?? 0));
    const res: PortfolioPerformanceResponse = {
      scope,
      total_market_value_minor: summary.total_value_minor,
      total_cost_basis_minor: summary.total_cost_basis_minor,
      unrealized_gain_minor: summary.unrealized_gain_minor,
      unrealized_gain_bps: summary.unrealized_gain_bps ?? 0,
      has_stale_quotes: false,
      quote_as_of: new Date().toISOString(),
      by_asset_class: summary.by_asset_class,
      by_account_class: summary.by_account_class,
      top_gainers: movers.slice(0, 4),
      top_losers: [],
    };
    return res;
  }

  if (pathname === '/api/v1/portfolio/growth-inflows') {
    return {
      scope,
      total_beginning_value_minor: 98_400_000,
      total_net_contributions_minor: 11_200_000,
      total_organic_growth_minor: 15_900_000,
      total_dividends_minor: 1_250_000,
      total_ending_value_minor: 126_750_000,
      weighted_growth_bps: 1615,
      statements: [],
    };
  }

  if (pathname === '/api/v1/portfolio/analytics') {
    const res: PortfolioQuantAnalytics = {
      scope,
      twrr_bps: 1485,
      xirr_bps: 1542,
      has_sufficient_history: true,
      spy_return_bps: demoStrictOfflineMode ? null : 1410,
      vti_return_bps: demoStrictOfflineMode ? null : 1395,
      projected_annual_dividend_minor: 1_965_000,
      portfolio_yield_bps: 155,
      tlh_opportunities: [
        {
          symbol: 'VXUS',
          account_id: 'demo-acc-taxable',
          account_name: 'Schwab Joint Brokerage',
          unrealized_loss_minor: 245_000,
          est_tax_savings_minor: 90_650,
          wash_sale_risk: false,
          wash_sale_reason: null,
        },
        {
          symbol: 'BND',
          account_id: 'demo-acc-taxable',
          account_name: 'Schwab Joint Brokerage',
          unrealized_loss_minor: 168_000,
          est_tax_savings_minor: 62_160,
          wash_sale_risk: true,
          wash_sale_reason: 'Recent purchase in Vanguard 401(k) — Jordan within 30-day wash-sale window',
        },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/cashflow/summary') {
    const month = params.get('month') ?? currentMonthKey();
    const months = Number(params.get('months') ?? '1') || 1;
    const source = params.get('source') ?? 'auto';
    return buildCashflowSummary(month, months, source);
  }

  if (pathname === '/api/v1/cashflow/model') {
    const res: CashflowModelResponse = {
      scope,
      income_streams: [
        { id: 'demo-inc-alex', name: 'Northstar Systems Salary + RSU', owner_user_id: ALEX_ID, cadence: 'monthly', amount_minor: 1_320_000, monthly_equivalent_minor: 1_320_000, gross_monthly_minor: 2_040_000, tax_monthly_minor: 520_000, pretax_deductions_monthly_minor: 200_000, net_monthly_minor: 1_320_000, is_pretax: false },
        { id: 'demo-inc-jordan', name: 'Redwood Bio Salary', owner_user_id: JORDAN_ID, cadence: 'monthly', amount_minor: 960_000, monthly_equivalent_minor: 960_000, gross_monthly_minor: 1_540_000, tax_monthly_minor: 385_000, pretax_deductions_monthly_minor: 195_000, net_monthly_minor: 960_000, is_pretax: false },
      ],
      fixed_expenses: [
        { id: 'demo-fix-mtg', name: 'Mortgage & Property Tax', category: 'Housing', monthly_amount_minor: 420_000 },
        { id: 'demo-fix-care', name: 'Childcare Tuition', category: 'Childcare', monthly_amount_minor: 220_000 },
        { id: 'demo-fix-util', name: 'Utilities & Insurance', category: 'Utilities', monthly_amount_minor: 330_000 },
      ],
      everyday_expenses: {
        low_minor: 310_000,
        typical_minor: 410_000,
        high_minor: 520_000,
        categories: [
          { name: 'Groceries & Dining', low_minor: 170_000, typical_minor: 215_000, high_minor: 270_000 },
          { name: 'Travel & Lifestyle', low_minor: 140_000, typical_minor: 195_000, high_minor: 250_000 },
        ],
      },
      sporadic_buckets: [
        { id: 'demo-sp-travel', name: 'Annual Family Travel', annual_amount_minor: 720_000, monthly_reserve_minor: 60_000 },
      ],
      investment_allocations: [
        { id: 'demo-inv-schwab', label: 'Schwab Joint Brokerage', target_account_id: 'demo-acc-taxable', account_name: 'Schwab Joint Brokerage', monthly_amount_minor: 420_000, source: 'post_tax_surplus' },
        { id: 'demo-inv-529', label: 'my529 College Savings', target_account_id: 'demo-acc-529', account_name: 'my529 College Savings', monthly_amount_minor: 200_000, source: 'post_tax_surplus' },
      ],
      summary: {
        monthly_income_minor: 2_340_000,
        monthly_gross_income_minor: 3_580_000,
        monthly_tax_minor: 905_000,
        monthly_net_income_minor: 2_340_000,
        monthly_fixed_minor: 970_000,
        monthly_everyday_low_minor: 310_000,
        monthly_everyday_typical_minor: 410_000,
        monthly_everyday_high_minor: 520_000,
        monthly_sporadic_minor: 60_000,
        monthly_allocated_investments_minor: 620_000,
        monthly_unallocated_cash_minor: 0,
        projected_monthly_savings_low_minor: 720_000,
        projected_monthly_savings_typical_minor: 960_000,
        projected_monthly_savings_high_minor: 1_180_000,
        savings_rate_typical_bps: 4103,
      },
    };
    return res;
  }

  if (pathname === '/api/v1/cashflow/actuals-suggestion') {
    return {
      scope,
      months_analyzed: 6,
      transaction_count: demoTransactions.length,
      date_range_start: isoDateOffset(-180),
      date_range_end: isoDateOffset(0),
      monthly_low_minor: 310_000,
      monthly_typical_minor: 410_000,
      monthly_high_minor: 520_000,
      categories: [],
      recurring_candidates: [],
      inferred_investment_flows: [],
    };
  }

  if (pathname === '/api/v1/cashflow/recurring') {
    return {
      scope,
      inflows: [],
      outflows: [],
      monthly_recurring_outflow_minor: 970_000,
      monthly_recurring_inflow_minor: 2_280_000,
    };
  }

  if (pathname === '/api/v1/cashflow/ytd-model-suggestions') {
    return { scope, income_items: [], contribution_items: [], sources: [], tax_summary: null };
  }

  if (pathname === '/api/v1/cashflow/audit') {
    const month = params.get('month') ?? currentMonthKey();
    const res: CashflowAuditResponse = {
      scope,
      month,
      period_start: `${month}-01`,
      period_end: `${month}-28`,
      status: 'healthy',
      checks_passed: 6,
      checks_total: 6,
      flags: [],
    };
    return res;
  }

  if (pathname === '/api/v1/budgets/flex') {
    const month = params.get('month') ?? currentMonthKey();
    const res: FlexBudgetResponse = {
      month,
      period: 'monthly',
      period_label: month,
      scope,
      days_in_month: 30,
      day_of_month: 18,
      expected_pace_bps: 6000,
      expected_income_minor: 2_340_000,
      actual_income_minor: 2_340_000,
      total_budgeted_minor: 1_450_000,
      total_spent_minor: 1_380_000,
      flexible_target_minor: 480_000,
      flexible_spent_minor: 410_000,
      safe_to_spend_minor: 70_000,
      buckets: [
        {
          bucket: 'fixed',
          label: 'Fixed Commitments',
          target_minor: 970_000,
          spent_minor: 970_000,
          remaining_minor: 0,
          pace_status: 'on_track',
          categories: [
            { category_id: 'cat-housing', category_name: 'Housing & Mortgage', target_minor: 420_000, spent_minor: 420_000, remaining_minor: 0 },
            { category_id: 'cat-childcare', category_name: 'Childcare & Education', target_minor: 220_000, spent_minor: 220_000, remaining_minor: 0 },
          ],
        },
        {
          bucket: 'flexible',
          label: 'Flexible Spending',
          target_minor: 480_000,
          spent_minor: 410_000,
          remaining_minor: 70_000,
          pace_status: 'on_track',
          categories: [
            { category_id: 'cat-groceries', category_name: 'Groceries & Dining', target_minor: 250_000, spent_minor: 215_000, remaining_minor: 35_000 },
            { category_id: 'cat-travel', category_name: 'Travel & Lifestyle', target_minor: 230_000, spent_minor: 195_000, remaining_minor: 35_000 },
          ],
        },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/transactions') {
    const limit = Number(params.get('limit') ?? '50') || 50;
    const offset = Number(params.get('offset') ?? '0') || 0;
    const search = (params.get('search') ?? '').trim().toLowerCase();
    const accountId = params.get('account_id') ?? '';
    const categoryId = params.get('category_id') ?? '';
    const categoryIds = params.get('category_ids') ?? '';
    const tagFilter = (params.get('tag') ?? '').trim().toLowerCase();

    const visibleAccountIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    let list = demoTransactions.filter(
      (t) =>
        t.status !== 'removed' &&
        t.status !== 'split_parent' &&
        visibleAccountIds.has(t.account_id),
    );
    if (accountId) list = list.filter((t) => t.account_id === accountId);
    if (categoryId) list = list.filter((t) => t.category_id === categoryId);
    if (categoryIds) {
      const cids = categoryIds.split(',').map((s) => s.trim()).filter(Boolean);
      const wantUncat = cids.includes('__uncategorized__');
      list = list.filter(
        (t) => (wantUncat && !t.category_id) || (t.category_id != null && cids.includes(t.category_id)),
      );
    }
    if (tagFilter) {
      list = list.filter((t) => (t.tags ?? []).some((tg) => tg.toLowerCase() === tagFilter));
    }
    if (search) {
      list = list.filter(
        (t) =>
          (t.merchant_normalized ?? '').toLowerCase().includes(search) ||
          t.merchant_raw.toLowerCase().includes(search) ||
          t.description_raw.toLowerCase().includes(search),
      );
    }
    return {
      items: list.slice(offset, offset + limit),
      total: list.length,
    };
  }

  if (pathname === '/api/v1/transactions/suggest-categories') {
    const minConfidence = Number(params.get('min_confidence_bps') ?? '6500') || 6500;
    return { suggestions: computeDemoBayesSuggestions(scope, minConfidence) };
  }

  if (pathname === '/api/v1/transactions/auto-categorize' && method === 'POST') {
    const body = (options?.body ?? {}) as { min_confidence_bps?: number; dry_run?: boolean };
    const minConfidence = body.min_confidence_bps ?? 7500;
    const suggestions = computeDemoBayesSuggestions(scope, minConfidence);
    const sugMap = new Map(suggestions.map((s) => [s.transaction_id, s]));
    if (!body.dry_run && suggestions.length > 0) {
      demoTransactions = demoTransactions.map((tx) => {
        const hit = sugMap.get(tx.id);
        if (!hit) return tx;
        return {
          ...tx,
          category_id: hit.suggested_category_id,
          category_name: hit.suggested_category_name,
        };
      });
    }
    return {
      updated_count: suggestions.length,
      suggestions,
      dry_run: Boolean(body.dry_run),
    };
  }

  if (pathname.startsWith('/api/v1/transactions/') && pathname.endsWith('/receipt')) {
    const txId = decodeURIComponent(pathname.split('/')[4] ?? '');
    const tx = demoTransactions.find((t) => t.id === txId);
    if (!tx) throw new Error('Transaction not found');
    if (method === 'POST') {
      const body = (options?.body ?? {}) as { document_id?: string };
      let docId = body.document_id;
      if (!docId) {
        const fileEntry = options?.formData?.get('file');
        const fileName =
          fileEntry && typeof fileEntry === 'object' && 'name' in fileEntry
            ? String((fileEntry as File).name)
            : 'receipt.pdf';
        docId = `demo-receipt-${Date.now()}`;
        const merchantLabel = tx.merchant_normalized ?? tx.merchant_raw;
        DEMO_DOCUMENTS.unshift({
          id: docId,
          household_id: HOUSEHOLD_ID,
          owner_user_id: ALEX_ID,
          owner_display_name: 'Alex Chen',
          series_key: `receipt-${txId}`,
          title: `Receipt — ${merchantLabel} (${tx.posted_date})`,
          category: 'other',
          document_date: tx.posted_date,
          version_number: 1,
          filename: fileName,
          file_ext: fileName.includes('.') ? `.${fileName.split('.').pop()}` : '.pdf',
          sha256: '00'.repeat(32),
          byte_size: 24500,
          visibility: 'household',
          structured_summary: { summary: `Attached receipt for ${merchantLabel}` },
          raw_text_char_count: 120,
          notes_count: 0,
          notes: [],
          routed_targets: [],
          pending_clarifications: [],
          has_raw_file: false,
          created_at: new Date().toISOString(),
        });
      }
      demoTransactions = demoTransactions.map((t) =>
        t.id === txId ? { ...t, receipt_document_id: docId } : t,
      );
      return { transaction_id: txId, receipt_document_id: docId };
    }
    if (method === 'DELETE') {
      demoTransactions = demoTransactions.map((t) =>
        t.id === txId ? { ...t, receipt_document_id: null } : t,
      );
      return { transaction_id: txId, receipt_document_id: null };
    }
  }

  if (pathname === '/api/v1/transactions/bulk' && method === 'POST') {
    const body = (options?.body ?? {}) as {
      tx_ids?: string[];
      category_id?: string | null;
      add_tags?: string[];
      remove_tags?: string[];
      is_excluded_from_cashflow?: boolean;
      is_reviewed?: boolean;
    };
    const idSet = new Set(body.tx_ids ?? []);
    const addTags = (body.add_tags ?? []).map((s) => s.trim()).filter(Boolean);
    const removeTags = new Set((body.remove_tags ?? []).map((s) => s.trim().toLowerCase()));
    let updatedCount = 0;

    demoTransactions = demoTransactions.map((tx) => {
      if (!idSet.has(tx.id) || tx.status === 'removed' || tx.status === 'split_parent') {
        return tx;
      }
      updatedCount += 1;
      const nextCatId = body.category_id !== undefined ? body.category_id : tx.category_id;
      const nextCatName =
        nextCatId == null
          ? null
          : demoCategories.find((c) => c.id === nextCatId)?.name ?? tx.category_name ?? null;
      const existingTags = tx.tags ?? [];
      const mergedTags = [
        ...existingTags.filter((tg) => !removeTags.has(tg.toLowerCase())),
        ...addTags.filter((tg) => !existingTags.some((e) => e.toLowerCase() === tg.toLowerCase())),
      ];
      return {
        ...tx,
        category_id: nextCatId,
        category_name: nextCatName,
        tags: mergedTags,
        is_excluded_from_cashflow:
          body.is_excluded_from_cashflow !== undefined
            ? body.is_excluded_from_cashflow
            : tx.is_excluded_from_cashflow,
        is_reviewed: body.is_reviewed !== undefined ? body.is_reviewed : tx.is_reviewed,
      };
    });

    return { updated_count: updatedCount, tx_ids: [...idSet] };
  }

  if (pathname === '/api/v1/transactions/match-transfers' && method === 'POST') {
    return { matched_pairs: 0 };
  }

  if (pathname.startsWith('/api/v1/transactions/') && pathname.endsWith('/split')) {
    const txId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'POST') {
      const parent = demoTransactions.find((t) => t.id === txId);
      if (!parent || parent.status === 'split_parent' || parent.parent_transaction_id) {
        throw new Error('Transaction cannot be split');
      }
      const body = (options?.body ?? {}) as {
        splits?: Array<{ amount_minor: number; category_id?: string | null; notes?: string | null; tags?: string[] }>;
      };
      const splits = body.splits ?? [];
      if (splits.length < 2) {
        throw new Error('At least 2 split parts are required');
      }
      const sum = splits.reduce((acc, s) => acc + Math.trunc(s.amount_minor), 0);
      if (sum !== parent.amount_minor) {
        throw new Error('Split amounts must sum to exact transaction total');
      }
      const sameSign = splits.every((s) =>
        parent.amount_minor < 0 ? s.amount_minor < 0 : s.amount_minor > 0,
      );
      if (!sameSign) {
        throw new Error('Split parts must be non-zero with the same sign as parent');
      }
      const children: TransactionDTO[] = splits.map((s, idx) => {
        const catId = s.category_id !== undefined ? s.category_id : parent.category_id;
        const catName =
          catId == null ? null : demoCategories.find((c) => c.id === catId)?.name ?? null;
        return {
          ...parent,
          id: `${parent.id}-split-${Date.now()}-${idx + 1}`,
          status: 'posted',
          parent_transaction_id: parent.id,
          amount_minor: Math.trunc(s.amount_minor),
          category_id: catId,
          category_name: catName,
          notes: s.notes ?? parent.notes,
          tags: s.tags ?? [...(parent.tags ?? [])],
          is_excluded_from_cashflow: false,
        };
      });
      demoTransactions = [
        ...demoTransactions.map((t) =>
          t.id === parent.id
            ? { ...t, status: 'split_parent' as const, is_excluded_from_cashflow: true }
            : t,
        ),
        ...children,
      ];
      return { parent_id: parent.id, splits: children };
    }
    if (method === 'DELETE') {
      const target = demoTransactions.find((t) => t.id === txId);
      const parentId = target?.parent_transaction_id ?? target?.id ?? txId;
      demoTransactions = demoTransactions
        .filter((t) => t.parent_transaction_id !== parentId)
        .map((t) =>
          t.id === parentId
            ? { ...t, status: 'posted' as const, is_excluded_from_cashflow: false }
            : t,
        );
      return { ok: true, parent_id: parentId };
    }
  }

  if (pathname.startsWith('/api/v1/transactions/') && method === 'PATCH') {
    const txId = pathname.split('/')[4];
    const body = (options?.body ?? {}) as Partial<TransactionDTO>;
    demoTransactions = demoTransactions.map((t) => {
      if (t.id !== txId) return t;
      const nextCatId = body.category_id !== undefined ? body.category_id : t.category_id;
      const nextCatName =
        nextCatId == null
          ? null
          : demoCategories.find((c) => c.id === nextCatId)?.name ?? t.category_name ?? null;
      return { ...t, ...body, category_id: nextCatId, category_name: nextCatName };
    });
    return demoTransactions.find((t) => t.id === txId) ?? demoTransactions[0];
  }

  if (pathname === '/api/v1/categories') {
    if (method === 'POST') {
      const body = (options?.body ?? {}) as Partial<CategoryDTO>;
      const created: CategoryDTO = {
        id: `cat-demo-${Date.now()}`,
        name: (body.name ?? 'Custom Category').trim() || 'Custom Category',
        group_type: body.group_type ?? 'expense',
        color: body.color ?? '#6366F1',
      };
      demoCategories = [...demoCategories, created];
      return created;
    }
    return { categories: demoCategories };
  }

  if (pathname.startsWith('/api/v1/categories/')) {
    const catId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'PATCH') {
      const body = (options?.body ?? {}) as Partial<CategoryDTO>;
      demoCategories = demoCategories.map((c) => (c.id === catId ? { ...c, ...body } : c));
      const updated = demoCategories.find((c) => c.id === catId);
      if (updated) {
        demoTransactions = demoTransactions.map((t) =>
          t.category_id === catId ? { ...t, category_name: updated.name } : t,
        );
      }
      return updated ?? { ok: true };
    }
    if (method === 'DELETE') {
      demoCategories = demoCategories.filter((c) => c.id !== catId);
      demoTransactions = demoTransactions.map((t) =>
        t.category_id === catId ? { ...t, category_id: null, category_name: null } : t,
      );
      return { deleted: true, id: catId };
    }
  }

  if (pathname === '/api/v1/rules') {
    if (method === 'POST') {
      const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
      const nextPriority =
        body.priority ??
        (demoRules.length > 0 ? Math.max(...demoRules.map((r) => r.priority)) + 10 : 10);
      const created: CategorizationRuleDTO = {
        id: `demo-rule-${Date.now()}`,
        name: (body.name ?? 'New Rule').trim() || 'New Rule',
        priority: nextPriority,
        match_field: body.match_field ?? 'merchant',
        match_operator: body.match_operator ?? 'contains',
        match_value: body.match_value ?? '',
        account_id: body.account_id ?? null,
        match_field_2: body.match_field_2 ?? null,
        match_operator_2: body.match_operator_2 ?? null,
        match_value_2: body.match_value_2 ?? null,
        match_combinator: body.match_combinator ?? 'AND',
        amount_direction: body.amount_direction ?? null,
        assign_category_id: body.assign_category_id ?? null,
        assign_merchant_name: body.assign_merchant_name ?? null,
        mark_as_transfer: Boolean(body.mark_as_transfer),
        is_active: body.is_active ?? true,
        stop_processing: body.stop_processing ?? true,
      };
      demoRules = [...demoRules, created].sort((a, b) => a.priority - b.priority);
      return created;
    }
    return { rules: [...demoRules].sort((a, b) => a.priority - b.priority) };
  }

  if (pathname === '/api/v1/rules/reorder' && method === 'PUT') {
    const body = (options?.body ?? {}) as { rule_ids?: string[] };
    const order = body.rule_ids ?? [];
    const rank = new Map(order.map((id, i) => [id, (i + 1) * 10]));
    demoRules = demoRules
      .map((r) => ({ ...r, priority: rank.get(r.id) ?? r.priority }))
      .sort((a, b) => a.priority - b.priority);
    return { rules: demoRules };
  }

  if (pathname === '/api/v1/rules/preview' && method === 'POST') {
    const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
    const targetCatName =
      body.assign_category_id != null
        ? demoCategories.find((c) => c.id === body.assign_category_id)?.name ?? 'Selected'
        : body.mark_as_transfer
          ? 'Transfer'
          : 'Unchanged';
    const matched = demoTransactions.filter(
      (tx) => tx.status !== 'removed' && tx.status !== 'split_parent' && demoRuleMatchesTx(tx, body),
    );
    const sample_matches: RulePreviewSample[] = matched.slice(0, 10).map((tx) => {
      const willChange =
        (body.assign_category_id != null && tx.category_id !== body.assign_category_id) ||
        (Boolean(body.mark_as_transfer) && !tx.is_internal_transfer);
      return {
        id: tx.id,
        posted_date: tx.posted_date,
        merchant: tx.merchant_normalized ?? tx.merchant_raw,
        description: tx.description_raw,
        amount_minor: tx.amount_minor,
        current_category_name: tx.category_name ?? 'Uncategorized',
        new_category_name: targetCatName,
        will_change: willChange,
      };
    });
    const wouldUpdate = sample_matches.filter((s) => s.will_change).length;
    const res: RulePreviewResponse = {
      matched_count: matched.length,
      would_update_count: wouldUpdate,
      already_matching_count: matched.length - wouldUpdate,
      sample_matches,
    };
    return res;
  }

  if (pathname === '/api/v1/rules/apply' && method === 'POST') {
    const body = (options?.body ?? {}) as { dry_run?: boolean; rule_id?: string | null };
    const orderedRules = [...demoRules]
      .filter((r) => r.is_active && (!body.rule_id || r.id === body.rule_id))
      .sort((a, b) => a.priority - b.priority);
    let matchedCount = 0;
    let updatedCount = 0;
    const nextTransactions = demoTransactions.map((tx) => {
      if (tx.status === 'removed' || tx.status === 'split_parent') return tx;
      let curr = { ...tx };
      let txMatched = false;
      let txChanged = false;
      for (const rule of orderedRules) {
        if (!demoRuleMatchesTx(curr, rule)) continue;
        txMatched = true;
        if (rule.assign_category_id && curr.category_id !== rule.assign_category_id) {
          curr.category_id = rule.assign_category_id;
          curr.category_name =
            demoCategories.find((c) => c.id === rule.assign_category_id)?.name ?? curr.category_name;
          txChanged = true;
        }
        if (rule.assign_merchant_name && curr.merchant_normalized !== rule.assign_merchant_name) {
          curr.merchant_normalized = rule.assign_merchant_name;
          txChanged = true;
        }
        if (rule.mark_as_transfer && !curr.is_internal_transfer) {
          curr.is_internal_transfer = true;
          curr.is_excluded_from_cashflow = true;
          txChanged = true;
        }
        if (rule.stop_processing ?? true) break;
      }
      if (txMatched) matchedCount += 1;
      if (txChanged) updatedCount += 1;
      return curr;
    });
    if (!body.dry_run) {
      demoTransactions = nextTransactions;
    }
    return { matched_count: matchedCount, updated_count: updatedCount, dry_run: Boolean(body.dry_run) };
  }

  if (pathname.startsWith('/api/v1/rules/')) {
    const ruleId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'PATCH') {
      const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
      demoRules = demoRules.map((r) => (r.id === ruleId ? { ...r, ...body } : r));
      return demoRules.find((r) => r.id === ruleId) ?? { ok: true };
    }
    if (method === 'DELETE') {
      demoRules = demoRules.filter((r) => r.id !== ruleId);
      return { deleted: true, id: ruleId };
    }
  }

  if (pathname === '/api/v1/tax/jurisdictions') {
    return {
      filing_statuses: DEFAULT_FILING_STATUSES,
      states: DEFAULT_US_STATES,
    };
  }

  if (pathname === '/api/v1/tax/profile') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const incoming = options.body as Partial<TaxProfile>;
      const yr = incoming.tax_year ?? 2026;
      const updated: TaxProfile = { ...(demoTaxProfiles[yr] ?? demoTaxProfiles[2026]!), ...incoming, tax_year: yr };
      demoTaxProfiles[yr] = updated;
      return updated;
    }
    const taxYear = Number(params.get('tax_year') ?? '2026') || 2026;
    return demoTaxProfiles[taxYear] ?? demoTaxProfiles[2026]!;
  }

  if (pathname === '/api/v1/tax/estimate') {
    const taxYear = Number(params.get('tax_year') ?? '2026') || 2026;
    return buildTaxEstimate(taxYear);
  }

  if (pathname === '/api/v1/tax/paystubs') {
    return { paystubs: demoPaystubs };
  }

  if (pathname === '/api/v1/checklist') {
    return buildChecklistResponse(params.get('member_id'));
  }

  if (pathname.startsWith('/api/v1/checklist/') && pathname.endsWith('/status') && method === 'PATCH') {
    const taskKey = decodeURIComponent(pathname.split('/')[4] ?? '');
    const body = (options?.body ?? {}) as { status?: string };
    demoChecklistItems = demoChecklistItems.map((item) =>
      item.task_key === taskKey ? { ...item, status: body.status ?? item.status } : item,
    );
    return demoChecklistItems.find((item) => item.task_key === taskKey) ?? { ok: true };
  }

  if (pathname === '/api/v1/checklist/custom' && method === 'POST') {
    const body = (options?.body ?? {}) as { title?: string; description?: string; member_id?: string };
    const created: ChecklistItem = {
      task_key: `demo-custom-${Date.now()}`,
      id: `demo-custom-${Date.now()}`,
      member_id: body.member_id ?? ALEX_ID,
      owner_user_id: body.member_id ?? ALEX_ID,
      owner_name: body.member_id === JORDAN_ID ? 'Jordan Chen' : 'Alex Chen',
      owner_display_name: body.member_id === JORDAN_ID ? 'Jordan Chen' : 'Alex Chen',
      title: body.title ?? 'Custom Task',
      description: body.description ?? '',
      category: 'general',
      task_type: 'verify',
      status: 'pending',
      is_custom: true,
    };
    demoChecklistItems = [created, ...demoChecklistItems];
    return created;
  }

  if (pathname === '/api/v1/actions/pending') {
    return { scope, actions: demoPendingActions };
  }

  if (pathname.startsWith('/api/v1/actions/pending/') && pathname.endsWith('/dismiss')) {
    const id = decodeURIComponent(pathname.split('/')[4] ?? '');
    demoPendingActions = demoPendingActions.filter((a) => a.id !== id);
    return { dismissed: true };
  }

  if (pathname === '/api/v1/advisor/recommendations') {
    const active = demoRecommendations.filter((r) => !r.dismissed);
    const res: AdvisorRecommendationsResponse = {
      scope,
      generated_at: new Date().toISOString(),
      disclaimer: 'Interactive demo mode using synthetic Alex & Jordan Chen household data.',
      health_score: 91,
      health_grade: 'A',
      health_pillars: [
        { key: 'liquidity', label: 'Emergency Liquidity', score: 24, max_score: 25, metric: '6.8 mo reserve', status: 'strong' },
        { key: 'savings', label: 'Savings Velocity', score: 23, max_score: 25, metric: '41.0% savings rate', status: 'strong' },
        { key: 'portfolio', label: 'Portfolio Diversification', score: 22, max_score: 25, metric: '98.5% low-cost index', status: 'strong' },
        { key: 'tax', label: 'Tax & Safe Harbor', score: 22, max_score: 25, metric: 'Q4 $2,850 CA gap', status: 'fair' },
      ],
      hnw_positioning: {
        age_bracket: '35-39',
        net_worth_minor: getScopeTotals(scope).nw,
        top_pct_label: 'Top 7%',
        hnw_tier: 'HENRY / Mass Affluent',
        next_tier_label: 'Very High Net Worth ($5M)',
        next_tier_threshold_minor: 500_000_000,
        gap_to_next_tier_minor: 500_000_000 - getScopeTotals(scope).nw,
        ladder: [
          { key: 'p50', label: 'Median (p50)', percentile: 50, threshold_minor: 14_200_000, reached: true },
          { key: 'p75', label: 'p75', percentile: 75, threshold_minor: 48_000_000, reached: true },
          { key: 'p90', label: 'Top 10% (p90)', percentile: 90, threshold_minor: 135_000_000, reached: true },
          { key: 'p95', label: 'Top 5% (p95)', percentile: 95, threshold_minor: 245_000_000, reached: false },
        ],
      },
      learning_modules: [
        {
          id: 'demo-lm-1',
          title: 'CA Safe Harbor & RSU Supplemental Withholding',
          category: 'Tax Optimization',
          summary: 'Why high earners in California frequently owe a Q4 estimated tax payment on RSU vests.',
          takeaways: ['Federal supplemental rate is 22%; CA is 10.23%.', 'Meeting 110% prior-year tax avoids penalties.'],
          key_takeaways: ['110% safe harbor avoids underpayment penalties'],
        },
      ],
      summary_counts: {
        high: active.filter((r) => r.severity === 'high').length,
        medium: active.filter((r) => r.severity === 'medium').length,
        low: active.filter((r) => r.severity === 'low').length,
      },
      recommendations: demoRecommendations,
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/advisor/recommendations/') && pathname.endsWith('/dismiss')) {
    const id = decodeURIComponent(pathname.split('/')[4] ?? '');
    demoRecommendations = demoRecommendations.map((r) => (r.id === id ? { ...r, dismissed: true } : r));
    return { ok: true };
  }

  if (pathname === '/api/v1/credit/summary') {
    return buildCreditSummary(scope);
  }

  if (pathname === '/api/v1/documents') {
    return { scope, documents: DEMO_DOCUMENTS };
  }

  if (pathname === '/api/v1/documents/ask') {
    const body = (options?.body ?? {}) as { query?: string };
    const res: DocumentAskResponse = {
      query: body.query ?? '2025 tax summary',
      scope,
      answer:
        'Based on your 2025 Chen Household Tax Return Packet, Federal AGI was $421,500 with $79,800 total Federal tax (18.93% effective rate) and $34,100 California total tax (8.09% effective rate). Your 2026 110% safe harbor targets are $87,780 Federal and $37,510 California.',
      citations: [
        {
          document_id: 'demo-doc-tax-2025',
          title: '2025 Chen Household Tax Return Packet',
          category: 'tax_returns',
          document_date: '2026-04-08',
          version_number: 1,
          section_label: 'Form 1040 · pp. 1–2',
          citation_label: '2025 Chen Household Tax Return Packet › Form 1040 · pp. 1–2',
          page_start: 1,
          snippet: 'Line 11 AGI $421,500; Line 24 Total Tax $79,800; Schedule A itemized $36,200.',
          score: 0.96,
          is_user_note: false,
        },
      ],
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/documents/') && pathname.endsWith('/preview')) {
    const docId = pathname.split('/')[4];
    const doc = DEMO_DOCUMENTS.find((d) => d.id === docId) ?? DEMO_DOCUMENTS[0]!;
    const res: DocumentPreviewResponse = {
      id: doc.id,
      title: doc.title,
      category: doc.category,
      document_date: doc.document_date,
      version_number: doc.version_number,
      filename: doc.filename,
      file_ext: doc.file_ext,
      byte_size: doc.byte_size,
      visibility: doc.visibility,
      has_raw_file: false,
      mime_type: 'application/pdf',
      structured_summary: doc.structured_summary ?? null,
      notes: doc.notes,
      chunks: [
        {
          chunk_index: 0,
          source_type: 'sub_document',
          section_label: 'Form 1040 · pp. 1–2',
          content: 'Synthetic preview of Form 1040 AGI $421,500 and CA Form 540 Total Tax $34,100.',
        },
      ],
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/documents/') && pathname.endsWith('/sub-documents')) {
    return {
      document_id: 'demo-doc-tax-2025',
      title: FILED_RETURN_2025.document_title,
      tax_year: FILED_RETURN_2025.tax_year,
      page_count: FILED_RETURN_2025.page_count,
      actuals: FILED_RETURN_2025.actuals,
      sub_documents: FILED_RETURN_2025.sub_documents,
      insights: FILED_RETURN_2025.insights,
    };
  }

  if (pathname === '/api/v1/events/upcoming') {
    return {
      scope,
      events: [
        {
          id: 'demo-ev-1',
          kind: 'tax_deadline',
          title: 'Q4 Federal & CA Estimated Tax Due ($2,850)',
          due_date: isoDateOffset(28),
          month_label: 'JAN',
          day_label: '15',
          days_until: 28,
          amount_minor: 285_000,
          severity: 'high',
          action_url: '/tax',
        },
        {
          id: 'demo-ev-2',
          kind: 'bill_due',
          title: 'Stanford FCU Mortgage Payment',
          due_date: isoDateOffset(9),
          month_label: 'DEC',
          day_label: '08',
          days_until: 9,
          amount_minor: 365_000,
          severity: 'medium',
          action_url: '/accounts',
        },
      ],
    };
  }

  if (pathname === '/api/v1/projections/forecast' || pathname === '/api/v1/projections/simulate') {
    return buildForecastResponse(scope);
  }

  if (pathname === '/api/v1/projections/monte-carlo') {
    const years = Math.min(40, Math.max(5, Number(params.get('years') ?? '20') || 20));
    const { nw } = getScopeTotals(scope);
    const baseYear = new Date().getFullYear();
    const bands = [];
    for (let i = 0; i <= years; i += 1) {
      const p50 = Math.round(nw * Math.pow(1.072, i) + i * 11_520_000 * Math.pow(1.03, i * 0.5));
      const spread = i === 0 ? 0 : Math.sqrt(i) * 0.14;
      const p10 = i === 0 ? nw : Math.round(p50 * Math.max(0.45, 1 - spread * 1.6));
      const p25 = i === 0 ? nw : Math.round(p50 * Math.max(0.65, 1 - spread * 0.85));
      const p75 = i === 0 ? nw : Math.round(p50 * (1 + spread * 0.95));
      const p90 = i === 0 ? nw : Math.round(p50 * (1 + spread * 1.9));
      bands.push({
        year: baseYear + i,
        p10_minor: p10,
        p25_minor: Math.max(p10, p25),
        p50_minor: Math.max(p25, p50),
        p75_minor: Math.max(p50, p75),
        p90_minor: Math.max(p75, p90),
      });
    }
    const last = bands[bands.length - 1]!;
    const res: MonteCarloResponse = {
      scope,
      years,
      simulations: 500,
      starting_net_worth_minor: nw,
      target_net_worth_minor: 480_000_000,
      probability_of_success_bps: 9140,
      final_p10_minor: last.p10_minor,
      final_p50_minor: last.p50_minor,
      final_p90_minor: last.p90_minor,
      bands,
    };
    return res;
  }

  if (pathname === '/api/v1/projections/assumptions') {
    return {
      use_cashflow_savings: true,
      cashflow_scenario: 'typical',
      use_unified_return: true,
      unified_return_bps: 700,
      inflation_bps: 280,
      horizon_years: 25,
      account_assumptions: [],
    };
  }

  if (pathname === '/api/v1/projections/milestones') {
    return {
      milestones: [
        { id: 'demo-ms-college', title: 'College 529 Funded', target_year: new Date().getFullYear() + 13, category: 'education', target_amount_minor: 22_000_000, impact_minor: 22_000_000, linked_person_name: 'Sam Chen' },
        { id: 'demo-ms-fi', title: 'Financial Independence Target', target_year: new Date().getFullYear() + 22, category: 'retirement', target_amount_minor: 480_000_000, impact_minor: 0, linked_person_name: null },
      ],
    };
  }

  if (pathname === '/api/v1/goals/annual') {
    const year = Number(params.get('year') ?? String(new Date().getFullYear())) || new Date().getFullYear();
    const res: AnnualGoalsResponse = {
      year,
      scope,
      goals: [
        { id: 'demo-g-401k', key: '401k_max', title: '2026 Household 401(k) Deferral ($47,000)', category: 'retirement', target_minor: 4_700_000, contributed_minor: 4_700_000, remaining_minor: 0, progress_bps: 10000, monthly_pace_needed_minor: 0, is_auto_fed: true, is_custom: false },
        { id: 'demo-g-hsa', key: 'hsa_max', title: '2026 HSA Contribution ($8,550 Family)', category: 'health', target_minor: 855_000, contributed_minor: 785_000, remaining_minor: 70_000, progress_bps: 9181, monthly_pace_needed_minor: 70_000, is_auto_fed: true, is_custom: false },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/estate/readiness') {
    const res: EstateReadinessResponse = {
      scope,
      policies: [
        { id: 'demo-pol-life', policy_type: 'term_life', label: '20-Year Term Life ($2M)', provider: 'Pacific Synthetic Life', coverage_minor: 200_000_000, annual_premium_minor: 145_000, renewal_date: '2027-05-01', status: 'active', document_id: null },
        { id: 'demo-pol-umb', policy_type: 'umbrella', label: 'Personal Umbrella Liability ($2M)', provider: 'Chubb Demo', coverage_minor: 200_000_000, annual_premium_minor: 48_000, renewal_date: '2027-02-15', status: 'active', document_id: null },
      ],
      checklist: [
        { item_key: 'revocable_trust', title: 'Revocable Living Trust & Pour-Over Will', status: 'complete', notes: 'Executed 2024' },
        { item_key: 'beneficiaries', title: '401(k) & HSA Beneficiary Designations', status: 'complete', notes: 'Verified' },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/calendar/annual') {
    const year = Number(params.get('year') ?? String(new Date().getFullYear())) || new Date().getFullYear();
    const res: AnnualCalendarResponse = {
      year,
      scope,
      months: Array.from({ length: 12 }, (_, idx) => ({
        month: idx + 1,
        month_name: new Date(year, idx, 1).toLocaleString('en-US', { month: 'long' }),
        events:
          idx === 0
            ? [{ id: 'demo-cal-1', title: 'Q4 Estimated Tax Deadline', event_date: `${year}-01-15`, category: 'tax', source: 'tax', amount_minor: 285_000, action_route: '/tax' }]
            : idx === 3
              ? [{ id: 'demo-cal-2', title: 'Federal & CA Tax Filing Deadline', event_date: `${year}-04-15`, category: 'tax', source: 'tax', amount_minor: null, action_route: '/tax' }]
              : [],
      })),
    };
    return res;
  }

  if (pathname === '/api/v1/strategies') {
    const res: WealthStrategiesResponse = {
      scope,
      strategies: [
        {
          id: 'demo-strat-mega-backdoor',
          title: 'Evaluate After-Tax 401(k) Mega Backdoor Roth',
          pillar: 'retirement',
          applicable: true,
          impact_minor: 1_850_000,
          status: 'recommended',
          summary: 'Northstar Systems 401(k) supports in-plan Roth conversions up to the $70,000 415(c) limit.',
          steps: ['Check plan summary for after-tax deferral toggle', 'Enable automatic daily Roth conversion'],
          action_route: '/forecast',
        },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/system/deployment-status') {
    return {
      version: '2.29.0',
      deployment_mode: 'local',
      remote_proxy: 'none',
      public_origin: null,
      tls_active: false,
      idle_timeout_seconds: 900,
    };
  }

  if (pathname === '/api/v1/system/privacy-egress') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const incoming = options.body as { strict_offline_mode?: boolean };
      demoStrictOfflineMode = Boolean(incoming.strict_offline_mode);
      if (demoStrictOfflineMode) {
        demoEgressLogs = [
          {
            timestamp: new Date().toISOString(),
            host: 'query1.finance.yahoo.com',
            provider: 'yfinance',
            method: 'GET',
            status_code: null,
            allowed: false,
            blocked_reason: 'strict_offline_mode',
            bytes_received: 0,
          },
          ...demoEgressLogs,
        ].slice(0, 200);
      }
    }
    const res: PrivacyEgressResponse = {
      strict_offline_mode: demoStrictOfflineMode,
      allowlist: DEMO_EGRESS_ALLOWLIST,
      recent_requests: demoEgressLogs,
      total_recorded: demoEgressLogs.length,
      blocked_count: demoEgressLogs.filter((entry) => !entry.allowed).length,
    };
    return res;
  }

  if (pathname === '/api/v1/system/scheduler-status') {
    const res: SchedulerStatusResponse = {
      state: demoStrictOfflineMode ? 'paused_locked' : 'active',
      status: demoStrictOfflineMode ? 'paused_locked' : 'active',
      active: !demoStrictOfflineMode,
      market_hours_active: true,
      quote_interval_seconds: 60,
      plaid_interval_minutes: 30,
      last_quote_sync_at: new Date(Date.now() - 60_000).toISOString(),
      last_plaid_sync_at: new Date(Date.now() - 1_800_000).toISOString(),
      watched_inbox_path: '~/FinInbox',
      watchdog_active: true,
      last_inbox_event_at: null,
    };
    return res;
  }

  if (pathname === '/api/v1/vault/backup/verify') {
    return {
      valid: true,
      format_version: 'fin-backup-v2',
      created_at: new Date().toISOString(),
      db_sha256: 'demo-synthetic-sha256',
      db_size_bytes: 1_048_576,
    };
  }

  if (pathname === '/api/v1/system/backups') {
    if (method === 'POST') {
      const stamp = new Date().toISOString().replace(/[:.]/g, '-');
      const filename = `fin-vault-${stamp}.finbackup`;
      const created: VaultBackupEntry = {
        filename,
        path: `${demoBackupDir.replace(/\/+$/, '')}/${filename}`,
        created_at: new Date().toISOString(),
        size_bytes: 1_268_400,
        db_sha256: `9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08`,
        app_version: '3.0.0',
        encrypted_verified: true,
      };
      demoVaultBackups = [created, ...demoVaultBackups];
      return { backup: created, backup_dir: demoBackupDir, backups: demoVaultBackups };
    }
    const res: VaultBackupsResponse = {
      backup_dir: demoBackupDir,
      backups: demoVaultBackups,
    };
    return res;
  }

  if (pathname === '/api/v1/system/backups/settings' && method === 'PUT') {
    const body = (options?.body ?? {}) as { backup_dir?: string };
    if (body.backup_dir?.trim()) {
      demoBackupDir = body.backup_dir.trim();
    }
    const res: VaultBackupsResponse = {
      backup_dir: demoBackupDir,
      backups: demoVaultBackups,
    };
    return res;
  }

  if (pathname === '/api/v1/system/backups/verify' && method === 'POST') {
    const body = (options?.body ?? {}) as { path?: string };
    const found =
      demoVaultBackups.find((b) => b.path === body.path) ?? demoVaultBackups[0];
    const res: VaultBackupVerifyResponse = {
      valid: Boolean(found),
      path: found?.path ?? body.path ?? '',
      filename: found?.filename ?? 'fin-vault.finbackup',
      db_sha256: found?.db_sha256 ?? '',
      encrypted_db: true,
      app_version: '3.0.0',
      ...(found?.created_at ? { created_at: found.created_at } : {}),
    };
    return res;
  }

  if (pathname === '/api/v1/system/llm') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const b = options.body as { provider?: string; base_url?: string; model?: string };
      demoLlmSettings = {
        ...demoLlmSettings,
        ...(b.provider ? { provider: b.provider } : {}),
        ...(b.base_url ? { base_url: b.base_url } : {}),
        ...(b.model ? { model: b.model } : {}),
      };
    }
    return demoLlmSettings;
  }

  if (pathname === '/api/v1/system/llm/test' && method === 'POST') {
    const b = (options?.body as { provider?: string; base_url?: string; model?: string }) ?? {};
    return {
      reachable: false,
      provider: b.provider ?? demoLlmSettings.provider,
      base_url: b.base_url ?? demoLlmSettings.base_url,
      model: b.model ?? demoLlmSettings.model,
      installed_models: [],
      model_available: false,
      error: 'Browser Demo runs offline without a local loopback daemon.',
      install_hint: `ollama pull ${b.model ?? 'gemma3:4b'}`,
    };
  }

  if (pathname === '/api/v1/system/finance-audit') {
    const checks = [
      'net_worth_equation',
      'net_worth_realtime_parity',
      'portfolio_holdings_account_parity',
      'portfolio_no_misplaced_529_holdings',
      'cashflow_sankey_income_expense_balance',
      'cashflow_no_unallocated_cash',
      'ledger_transfer_pair_reconciliation',
      'tax_2025_safe_harbor_link',
      'tax_minor_unit_precision',
      'credit_tradeline_account_parity',
      'household_scope_isolation',
      'checklist_member_totals_parity',
      'forecast_starting_nw_parity',
    ].map((id, idx) => ({
      id,
      pillar: idx < 2 ? 'net_worth' : idx < 4 ? 'portfolio' : idx < 7 ? 'cashflow' : 'goals',
      title: id.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      status: 'pass',
      detail: 'Verified 100% consistent in synthetic demo dataset.',
    }));
    return {
      scope,
      month: currentMonthKey(),
      overall_status: 'pass',
      score_pct: 100,
      passed_count: checks.length,
      warn_count: 0,
      fail_count: 0,
      checks,
      run_at: new Date().toISOString(),
    };
  }

  return {};
}
