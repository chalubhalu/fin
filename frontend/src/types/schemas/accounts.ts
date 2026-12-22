import { z } from 'zod';
import {
  CurrencyBreakdownSchema,
  SharedOwnerSchema,
  SyncHealthSchema,
  ViewScopeSchema,
} from './common';

export const AccountLiabilityDetailSchema = z.object({
  liability_type: z.string(),
  apr_bps: z.number().int().nullable().optional(),
  minimum_payment_minor: z.number().int().nullable().optional(),
  last_statement_balance_minor: z.number().int().nullable().optional(),
  next_payment_due_date: z.string().nullable().optional(),
  last_payment_amount_minor: z.number().int().nullable().optional(),
  is_overdue: z.boolean().default(false),
  origination_principal_minor: z.number().int().nullable().optional(),
  ytd_interest_paid_minor: z.number().int().nullable().optional(),
  ytd_principal_paid_minor: z.number().int().nullable().optional(),
  maturity_date: z.string().nullable().optional(),
});
export type AccountLiabilityDetail = z.infer<typeof AccountLiabilityDetailSchema>;

export const AccountDTOSchema = z.object({
  id: z.string(),
  institution_id: z.string().nullable(),
  custom_institution_name: z.string().nullable().optional(),
  institution_display_name: z.string().optional(),
  logo_data_url: z.string().nullable().optional(),
  name: z.string(),
  mask_last4: z.string().nullable(),
  account_class: z.string(),
  account_subtype: z.string(),
  is_liability: z.boolean(),
  ownership_scope: z.enum(['individual', 'shared']),
  visibility: z.enum(['private', 'household']),
  owner_user_id: z.string(),
  owner_display_name: z.string().optional(),
  owner_avatar_data_url: z.string().nullable().optional(),
  owner_avatar_color: z.string().nullable().optional(),
  shared_owners: z.array(SharedOwnerSchema).optional(),
  currency: z.string().default('USD'),
  currency_exponent: z.number().int().optional(),
  current_balance_minor: z.number().int(),
  attributed_balance_minor: z.number().int(),
  split_bps: z.number().int(),
  sync_health: SyncHealthSchema,
  last_synced_at: z.string().nullable(),
  is_stale: z.boolean(),
  is_active: z.boolean(),
  proxy_symbol: z.string().nullable().optional(),
  liability_detail: AccountLiabilityDetailSchema.nullable().optional(),
});
export type AccountDTO = z.infer<typeof AccountDTOSchema>;

export const AccountsListResponseSchema = z.object({
  accounts: z.array(AccountDTOSchema),
  scope: ViewScopeSchema,
});

export const CrashAnomalySchema = z
  .object({
    account_id: z.string(),
    account_name: z.string().optional(),
    name: z.string().optional(),
    institution_id: z.string().nullable().optional(),
    previous_balance_minor: z.number().int().nullable().optional(),
    reported_balance_minor: z.number().int().nullable().optional(),
    protected_balance_minor: z.number().int().nullable().optional(),
    current_balance_minor: z.number().int().nullable().optional(),
    drop_minor: z.number().int().nullable().optional(),
    drop_bps: z.number().int().nullable().optional(),
    drop_pct_bps: z.number().int().nullable().optional(),
    direction: z.string().nullable().optional(),
    reason: z.string().nullable().optional(),
    message: z.string().nullable().optional(),
    recommended_actions: z.array(z.string()).nullable().optional(),
  })
  .passthrough();
export type CrashAnomaly = z.infer<typeof CrashAnomalySchema>;

export const NetWorthSummarySchema = z.object({
  scope: ViewScopeSchema,
  currency: z.string().default('USD'),
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  delta_30d_minor: z.number().int().nullable(),
  as_of: z.string(),
  account_count: z.number().int(),
  has_multi_currency: z.boolean().optional(),
  currency_breakdowns: z.array(CurrencyBreakdownSchema).optional(),
  crash_anomalies: z.array(CrashAnomalySchema).optional(),
});
export type NetWorthSummary = z.infer<typeof NetWorthSummarySchema>;

export const RealtimeAccountValuationSchema = z
  .object({
    account_id: z.string(),
    name: z.string().optional(),
    account_name: z.string().optional(),
    account_class: z.string().optional(),
    pricing_mode: z
      .enum(['live_holdings', 'constant_untracked', 'cash_or_liability'])
      .or(z.string()),
    pricing_note: z.string().nullable().optional(),
    value_minor: z.number().int().optional(),
    current_balance_minor: z.number().int().optional(),
    day_change_minor: z.number().int().nullable().optional(),
    day_change_bps: z.number().int().nullable().optional(),
    reason: z.string().nullable().optional(),
  })
  .passthrough();
export type RealtimeAccountValuation = z.infer<typeof RealtimeAccountValuationSchema>;

export const RealtimeNetWorthSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    currency: z.string().default('USD'),
    net_worth_minor: z.number().int(),
    assets_minor: z.number().int().optional(),
    liabilities_minor: z.number().int().optional(),
    day_change_minor: z.number().int().nullable().default(0),
    day_change_bps: z.number().int().nullable().optional(),
    live_priced_count: z.number().int().default(0),
    untracked_accounts: z.array(RealtimeAccountValuationSchema).default([]),
    crash_anomalies: z.array(CrashAnomalySchema).default([]),
    accounts: z.array(RealtimeAccountValuationSchema).default([]),
    as_of: z.string().nullable().optional(),
  })
  .passthrough();
export type RealtimeNetWorthResponse = z.infer<typeof RealtimeNetWorthSchema>;

export const NetWorthPointSchema = z.object({
  date: z.string(),
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  has_stale_accounts: z.boolean(),
  is_interpolated: z.boolean().optional(),
  is_projected: z.boolean().optional(),
  growth_pct_bps: z.number().int().nullable().optional(),
});
export type NetWorthPoint = z.infer<typeof NetWorthPointSchema>;

export const NetWorthTimeseriesSchema = z.object({
  scope: ViewScopeSchema,
  range: z.string(),
  points: z.array(NetWorthPointSchema),
});
export type NetWorthTimeseries = z.infer<typeof NetWorthTimeseriesSchema>;

export const AllocationBucketSchema = z.object({
  key: z.string(),
  label: z.string().optional(),
  value_minor: z.number().int(),
  percentage_bps: z.number().int(),
});
export type AllocationBucket = z.infer<typeof AllocationBucketSchema>;

export const GaugeAllocationBucketSchema = z.object({
  key: z.string(),
  label: z.string(),
  value_minor: z.number().int(),
  pct_bps: z.number().int(),
  color: z.string(),
});
export type GaugeAllocationBucket = z.infer<typeof GaugeAllocationBucketSchema>;

export const PortfolioAccountSummarySchema = z.object({
  account_id: z.string(),
  account_name: z.string(),
  account_type: z.string(),
  market_value_minor: z.number().int(),
  weight_bps: z.number().int(),
  holdings_count: z.number().int(),
  has_complete_cost_basis: z.boolean(),
  cost_basis_minor: z.number().int().nullable(),
  unrealized_gain_minor: z.number().int().nullable(),
  unrealized_gain_bps: z.number().int().nullable().optional(),
});
export type PortfolioAccountSummary = z.infer<typeof PortfolioAccountSummarySchema>;

export const PortfolioSummarySchema = z.object({
  scope: ViewScopeSchema,
  total_value_minor: z.number().int(),
  total_cost_basis_minor: z.number().int().nullable(),
  unrealized_gain_minor: z.number().int().nullable(),
  unrealized_gain_bps: z.number().int().nullable().optional(),
  has_complete_cost_basis: z.boolean().optional(),
  account_summaries: z.array(PortfolioAccountSummarySchema).optional(),
  quote_as_of: z.string().nullable().optional(),
  has_stale_quotes: z.boolean().optional(),
  by_asset_class: z.array(AllocationBucketSchema),
  by_account_class: z.array(AllocationBucketSchema),
  allocation_by_asset_type: z.array(GaugeAllocationBucketSchema).optional(),
  allocation_by_account_type: z.array(GaugeAllocationBucketSchema).optional(),
});
export type PortfolioSummary = z.infer<typeof PortfolioSummarySchema>;

export const HoldingDTOSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  account_name: z.string(),
  account_class: z.string().optional(),
  symbol: z.string(),
  name: z.string(),
  asset_class: z.string(),
  quantity_decimal: z.string(),
  unit_price_decimal: z.string(),
  market_value_minor: z.number().int(),
  cost_basis_minor: z.number().int().nullable(),
  cost_basis_method: z.string(),
  unrealized_gain_minor: z.number().int().nullable(),
  unrealized_gain_bps: z.number().int().nullable().optional(),
  as_of: z.string(),
  quote_as_of: z.string().nullable().optional(),
  price_is_stale: z.boolean().optional(),
  quote_source: z.string().optional(),
});
export type HoldingDTO = z.infer<typeof HoldingDTOSchema>;

export const QuoteRefreshResponseSchema = z.object({
  updated_count: z.number().int(),
  stale_count: z.number().int(),
  as_of: z.string(),
});
export type QuoteRefreshResponse = z.infer<typeof QuoteRefreshResponseSchema>;

export const HoldingsListSchema = z.object({
  holdings: z.array(HoldingDTOSchema),
});

export const TransactionDTOSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  account_name: z.string().nullable().optional(),
  account_mask_last4: z.string().nullable().optional(),
  institution_id: z.string().nullable().optional(),
  account_logo_data_url: z.string().nullable().optional(),
  posted_date: z.string(),
  amount_minor: z.number().int(),
  currency: z.string().default('USD'),
  status: z.enum(['pending', 'posted', 'removed', 'split_parent']),
  merchant_raw: z.string(),
  merchant_normalized: z.string().nullable(),
  description_raw: z.string(),
  category_id: z.string().nullable(),
  category_name: z.string().nullable().optional(),
  is_internal_transfer: z.boolean(),
  transfer_pair_tx_id: z.string().nullable().optional(),
  is_excluded_from_cashflow: z.boolean(),
  is_reviewed: z.boolean().optional(),
  notes: z.string().nullable(),
  import_batch_id: z.string().nullable().optional(),
  parent_transaction_id: z.string().nullable().optional(),
  tags: z.array(z.string()).optional(),
  receipt_document_id: z.string().nullable().optional(),
});
export type TransactionDTO = z.infer<typeof TransactionDTOSchema>;

export const TransactionsListSchema = z.object({
  items: z.array(TransactionDTOSchema),
  total: z.number().int(),
});

export const TransactionSplitResponseSchema = z.object({
  parent_id: z.string(),
  splits: z.array(TransactionDTOSchema),
});
export type TransactionSplitResponse = z.infer<typeof TransactionSplitResponseSchema>;

export const TransactionBulkResponseSchema = z
  .object({
    updated_count: z.number().int(),
    tx_ids: z.array(z.string()).optional(),
  })
  .passthrough();
export type TransactionBulkResponse = z.infer<typeof TransactionBulkResponseSchema>;

export const BayesSuggestionSchema = z
  .object({
    transaction_id: z.string(),
    suggested_category_id: z.string(),
    suggested_category_name: z.string(),
    confidence_bps: z.number().int(),
    matched_tokens: z.array(z.string()).optional().default([]),
  })
  .passthrough();
export type BayesSuggestionDTO = z.infer<typeof BayesSuggestionSchema>;

export const BayesSuggestionsResponseSchema = z
  .object({
    suggestions: z.array(BayesSuggestionSchema),
  })
  .passthrough();
export type BayesSuggestionsResponse = z.infer<typeof BayesSuggestionsResponseSchema>;

export const BayesAutoCategorizeResponseSchema = z
  .object({
    updated_count: z.number().int(),
    suggestions: z.array(BayesSuggestionSchema).optional(),
    dry_run: z.boolean().optional(),
  })
  .passthrough();
export type BayesAutoCategorizeResponse = z.infer<typeof BayesAutoCategorizeResponseSchema>;

export const LoanAmortizationScheduleRowSchema = z
  .object({
    month: z.number().int(),
    date: z.string(),
    payment_minor: z.number().int(),
    principal_minor: z.number().int(),
    interest_minor: z.number().int(),
    remaining_balance_minor: z.number().int(),
  })
  .passthrough();
export type LoanAmortizationScheduleRow = z.infer<typeof LoanAmortizationScheduleRowSchema>;

export const LoanAmortizationResponseSchema = z
  .object({
    account_id: z.string().optional(),
    principal_minor: z.number().int(),
    apr_bps: z.number().int(),
    term_months: z.number().int(),
    extra_monthly_minor: z.number().int().optional().default(0),
    monthly_payment_minor: z.number().int(),
    remaining_months: z.number().int(),
    payoff_date: z.string(),
    total_interest_minor: z.number().int(),
    months_saved: z.number().int().optional().default(0),
    interest_saved_minor: z.number().int().optional().default(0),
    accelerated_payoff_date: z.string().nullable().optional(),
    schedule: z.array(LoanAmortizationScheduleRowSchema),
  })
  .passthrough();
export type LoanAmortizationResponse = z.infer<typeof LoanAmortizationResponseSchema>;

export const JointCandidateSchema = z.object({
  primary_account: AccountDTOSchema,
  duplicate_account: AccountDTOSchema,
  match_reason: z.string(),
});
export type JointCandidate = z.infer<typeof JointCandidateSchema>;

export const JointCandidatesResponseSchema = z.object({
  candidates: z.array(JointCandidateSchema),
});

export const MergeJointResponseSchema = z.object({
  primary_account: AccountDTOSchema,
  suppressed_account_id: z.string(),
});

export const NetWorthCustomSnapshotSchema = z.object({
  id: z.string(),
  snapshot_date: z.string(),
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  note: z.string().nullable().optional(),
});
export type NetWorthCustomSnapshot = z.infer<typeof NetWorthCustomSnapshotSchema>;

export const NetWorthYoYGrowthSchema = z.object({
  year: z.number().int(),
  ending_net_worth_minor: z.number().int(),
  yoy_change_minor: z.number().int(),
  yoy_change_bps: z.number().int().nullable().optional(),
});

export const NetWorthHistoryResponseSchema = z.object({
  scope: ViewScopeSchema,
  range: z.string(),
  current_net_worth_minor: z.number().int(),
  period_start_net_worth_minor: z.number().int(),
  period_change_minor: z.number().int(),
  period_change_bps: z.number().int().nullable().optional(),
  cagr_bps: z.number().int().nullable().optional(),
  wealth_start_date: z.string().nullable().optional(),
  starting_net_worth_minor: z.number().int().optional(),
  since_start_cagr_bps: z.number().int().nullable().optional(),
  yoy_growth: z.array(NetWorthYoYGrowthSchema).optional(),
  custom_snapshots: z.array(NetWorthCustomSnapshotSchema).optional(),
  points: z.array(NetWorthPointSchema),
  projected_points: z.array(NetWorthPointSchema).optional(),
});
export type NetWorthHistoryResponse = z.infer<typeof NetWorthHistoryResponseSchema>;

export const NetWorthAccountBreakdownSchema = z.object({
  account_id: z.string(),
  account_name: z.string(),
  institution_id: z.string().nullable().optional(),
  account_class: z.string(),
  is_liability: z.boolean(),
  balance_minor: z.number().int(),
  today_balance_minor: z.number().int(),
  delta_vs_today_minor: z.number().int(),
  source: z.string(),
  snapshot_id: z.string().nullable().optional(),
  statement_id: z.string().nullable().optional(),
});
export type NetWorthAccountBreakdown = z.infer<typeof NetWorthAccountBreakdownSchema>;

export const NetWorthBreakdownResponseSchema = z.object({
  date: z.string(),
  scope: ViewScopeSchema,
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  today_net_worth_minor: z.number().int(),
  delta_vs_today_minor: z.number().int(),
  custom_snapshot: z
    .object({
      id: z.string(),
      assets_minor: z.number().int(),
      liabilities_minor: z.number().int(),
      net_worth_minor: z.number().int(),
      note: z.string().nullable().optional(),
    })
    .nullable()
    .optional(),
  accounts: z.array(NetWorthAccountBreakdownSchema),
});
export type NetWorthBreakdownResponse = z.infer<typeof NetWorthBreakdownResponseSchema>;

export const AccountSnapshotItemSchema = z.object({
  id: z.string(),
  snapshot_date: z.string(),
  balance_minor: z.number().int(),
  source: z.string(),
});
export const AccountSnapshotsResponseSchema = z.object({
  account_id: z.string(),
  account_name: z.string(),
  snapshots: z.array(AccountSnapshotItemSchema),
});
export type AccountSnapshotsResponse = z.infer<typeof AccountSnapshotsResponseSchema>;

export const PerformanceMoverSchema = z.object({
  symbol: z.string(),
  name: z.string(),
  market_value_minor: z.number().int(),
  unrealized_gain_minor: z.number().int().nullable(),
  unrealized_gain_bps: z.number().int().nullable().optional(),
});

export const PortfolioPerformanceResponseSchema = z.object({
  scope: ViewScopeSchema,
  total_market_value_minor: z.number().int(),
  total_cost_basis_minor: z.number().int().nullable(),
  unrealized_gain_minor: z.number().int().nullable(),
  unrealized_gain_bps: z.number().int().nullable().optional(),
  has_stale_quotes: z.boolean(),
  quote_as_of: z.string().nullable().optional(),
  by_asset_class: z.array(AllocationBucketSchema),
  by_account_class: z.array(AllocationBucketSchema),
  top_gainers: z.array(PerformanceMoverSchema),
  top_losers: z.array(PerformanceMoverSchema),
});
export type PortfolioPerformanceResponse = z.infer<typeof PortfolioPerformanceResponseSchema>;

export const PortfolioStatementDTOSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  account_name: z.string().optional(),
  period_start: z.string(),
  period_end: z.string(),
  beginning_value_minor: z.number().int(),
  ending_value_minor: z.number().int(),
  net_contributions_minor: z.number().int(),
  dividends_minor: z.number().int(),
  organic_growth_minor: z.number().int(),
  growth_bps: z.number().int(),
});

export const PortfolioDocIngestResponseSchema = z.object({
  statement: PortfolioStatementDTOSchema,
  warnings: z.array(z.string()),
});

export const PortfolioGrowthInflowsResponseSchema = z.object({
  scope: ViewScopeSchema,
  total_beginning_value_minor: z.number().int(),
  total_net_contributions_minor: z.number().int(),
  total_organic_growth_minor: z.number().int(),
  total_dividends_minor: z.number().int(),
  total_ending_value_minor: z.number().int(),
  weighted_growth_bps: z.number().int(),
  statements: z.array(PortfolioStatementDTOSchema),
});
export type PortfolioGrowthInflowsResponse = z.infer<typeof PortfolioGrowthInflowsResponseSchema>;

export const PortfolioBackfillResponseSchema = z.object({
  accounts_backfilled: z.number().int(),
  snapshots_written: z.number().int(),
  tickers_priced: z.number().int(),
});
export type PortfolioBackfillResponse = z.infer<typeof PortfolioBackfillResponseSchema>;

export const PortfolioTlhOpportunitySchema = z
  .object({
    symbol: z.string(),
    account_id: z.string(),
    account_name: z.string(),
    unrealized_loss_minor: z.number().int(),
    est_tax_savings_minor: z.number().int(),
    wash_sale_risk: z.boolean().default(false),
    wash_sale_reason: z.string().nullable().optional(),
  })
  .passthrough();
export type PortfolioTlhOpportunity = z.infer<typeof PortfolioTlhOpportunitySchema>;

export const PortfolioQuantAnalyticsSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    twrr_bps: z.number().int().nullable().optional(),
    xirr_bps: z.number().int().nullable().optional(),
    has_sufficient_history: z.boolean().default(false),
    spy_return_bps: z.number().int().nullable().optional(),
    vti_return_bps: z.number().int().nullable().optional(),
    projected_annual_dividend_minor: z.number().int().default(0),
    portfolio_yield_bps: z.number().int().default(0),
    tlh_opportunities: z.array(PortfolioTlhOpportunitySchema).default([]),
  })
  .passthrough();
export type PortfolioQuantAnalytics = z.infer<typeof PortfolioQuantAnalyticsSchema>;
