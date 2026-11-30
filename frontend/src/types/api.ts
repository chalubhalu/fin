import { z } from 'zod';

export const ViewScopeSchema = z.enum(['household', 'mine', 'partner']);
export type ViewScope = z.infer<typeof ViewScopeSchema>;

export const SyncHealthSchema = z.enum([
  'fresh',
  'aging',
  'syncing',
  'stale',
  'mfa_required',
  'error',
  'manual',
  'healthy',
]);
export type SyncHealth = z.infer<typeof SyncHealthSchema>;

export const HealthResponseSchema = z.object({
  status: z.string(),
  version: z.string(),
  vault_initialized: z.boolean(),
  vault_unlocked: z.boolean(),
  deployment_mode: z.string(),
});
export type HealthResponse = z.infer<typeof HealthResponseSchema>;

export const UserDTOSchema = z.object({
  id: z.string(),
  household_id: z.string(),
  email: z.string(),
  display_name: z.string(),
  role: z.string(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
});
export type UserDTO = z.infer<typeof UserDTOSchema>;

export const HouseholdDTOSchema = z.object({
  id: z.string(),
  name: z.string(),
  base_currency: z.string().default('USD'),
});
export type HouseholdDTO = z.infer<typeof HouseholdDTOSchema>;

export const AuthMeResponseSchema = z.object({
  user: UserDTOSchema,
  household: HouseholdDTOSchema,
  idle_timeout_seconds: z.number().int().optional(),
});
export type AuthMeResponse = z.infer<typeof AuthMeResponseSchema>;

export const SharedOwnerSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
});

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
  liability_detail: AccountLiabilityDetailSchema.nullable().optional(),
});
export type AccountDTO = z.infer<typeof AccountDTOSchema>;

export const AccountsListResponseSchema = z.object({
  accounts: z.array(AccountDTOSchema),
  scope: ViewScopeSchema,
});

export const CurrencyBreakdownSchema = z.object({
  currency: z.string(),
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  account_count: z.number().int(),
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

export const CategoryDTOSchema = z.object({
  id: z.string(),
  name: z.string(),
  group_type: z.enum(['income', 'expense', 'transfer']),
  color: z.string().nullable().optional(),
});
export type CategoryDTO = z.infer<typeof CategoryDTOSchema>;

export const CategoriesListSchema = z.object({
  categories: z.array(CategoryDTOSchema),
});

export const CategoryCashflowDTOSchema = z.object({
  category_id: z.string().nullable(),
  category_name: z.string(),
  group_type: z.string(),
  amount_minor: z.number().int(),
});

export const SankeyModelItemSchema = z.object({
  label: z.string(),
  monthly_amount_minor: z.number().int(),
  source: z.string().nullable().optional(),
  is_overridden: z.boolean().optional().default(false),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
});
export type SankeyModelItemDTO = z.infer<typeof SankeyModelItemSchema>;

export const SankeyNodeSchema = z.object({
  id: z.string(),
  label: z.string(),
  level: z.number().int(),
  kind: z.string(),
  amount_minor: z.number().int(),
  color: z.string(),
  pct_of_income_bps: z.number().int().nullable().optional(),
  category_ids: z.array(z.string()).optional(),
  tx_ids: z.array(z.string()).optional(),
  account_id: z.string().nullable().optional(),
  provenance: z.string().nullable().optional(),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
  model_items: z.array(SankeyModelItemSchema).nullable().optional(),
});
export type SankeyNodeDTO = z.infer<typeof SankeyNodeSchema>;

export const SankeyLinkSchema = z.object({
  source: z.string(),
  target: z.string(),
  amount_minor: z.number().int(),
  flow_type: z.string().nullable().optional(),
});

export const CashflowSummarySchema = z.object({
  month: z.string(),
  period_start: z.string().optional(),
  period_end: z.string().optional(),
  include_transfers: z.boolean().optional(),
  data_source: z.enum(['actuals', 'plan']).optional(),
  income_minor: z.number().int(),
  expense_minor: z.number().int(),
  net_cashflow_minor: z.number().int(),
  income_total_minor: z.number().int().optional(),
  expense_total_minor: z.number().int().optional(),
  savings_rate_bps: z.number().int().nullable(),
  by_category: z.array(CategoryCashflowDTOSchema),
  sankey_nodes: z.array(SankeyNodeSchema).optional(),
  sankey_links: z.array(SankeyLinkSchema).optional(),
  account_flow_nodes: z.array(SankeyNodeSchema).optional(),
  account_flow_links: z.array(SankeyLinkSchema).optional(),
});
export type CashflowSummary = z.infer<typeof CashflowSummarySchema>;

export const LedgerNetworkNodeSchema = z.object({
  id: z.string(),
  label: z.string(),
  party: z.enum(['internal', 'external']),
  role: z.enum([
    'depository',
    'credit',
    'investment',
    'loan',
    'external_source',
    'external_destination',
  ]),
  account_id: z.string().nullable().optional(),
  institution_name: z.string().optional(),
  account_class: z.string().optional(),
  account_subtype: z.string().optional(),
  is_liability: z.boolean().optional(),
  ledger_coverage: z.enum(['full', 'partial', 'balance_only']).nullable().optional(),
  tx_count: z.number().int(),
  opening_balance_minor: z.number().int().nullable().optional(),
  closing_balance_minor: z.number().int().nullable().optional(),
  balance_delta_minor: z.number().int().nullable().optional(),
  external_in_minor: z.number().int(),
  internal_in_minor: z.number().int(),
  internal_out_minor: z.number().int(),
  external_out_minor: z.number().int(),
  ledger_net_flow_minor: z.number().int(),
  variance_minor: z.number().int().nullable().optional(),
  variance_reason: z.string().nullable().optional(),
});
export type LedgerNetworkNode = z.infer<typeof LedgerNetworkNodeSchema>;

export const LedgerNetworkEdgeSchema = z.object({
  id: z.string(),
  source_id: z.string(),
  target_id: z.string(),
  source_label: z.string(),
  target_label: z.string(),
  source_party: z.enum(['internal', 'external']),
  target_party: z.enum(['internal', 'external']),
  edge_kind: z.enum([
    'internal_paired',
    'internal_one_sided',
    'external_inflow',
    'external_outflow',
  ]),
  reconciled: z.boolean(),
  amount_minor: z.number().int(),
  tx_count: z.number().int(),
  tx_ids: z.array(z.string()).optional(),
  note: z.string().nullable().optional(),
});
export type LedgerNetworkEdge = z.infer<typeof LedgerNetworkEdgeSchema>;

export const LedgerNetworkReconciliationSchema = z.object({
  external_inflows_minor: z.number().int(),
  external_outflows_minor: z.number().int(),
  net_external_cashflow_minor: z.number().int(),
  internal_paired_volume_minor: z.number().int(),
  internal_one_sided_out_minor: z.number().int(),
  internal_one_sided_in_minor: z.number().int(),
  unmatched_transfer_gap_minor: z.number().int(),
  total_ledger_net_flow_minor: z.number().int(),
  total_depository_credit_variance_minor: z.number().int(),
  accounts_total: z.number().int(),
  accounts_with_ledger: z.number().int(),
  accounts_balance_only: z.number().int(),
  equity_trades_excluded_count: z.number().int(),
  is_balanced: z.boolean(),
});
export type LedgerNetworkReconciliation = z.infer<typeof LedgerNetworkReconciliationSchema>;

export const LedgerNetworkResponseSchema = z.object({
  scope: ViewScopeSchema,
  start_date: z.string(),
  end_date: z.string(),
  nodes: z.array(LedgerNetworkNodeSchema),
  edges: z.array(LedgerNetworkEdgeSchema),
  reconciliation: LedgerNetworkReconciliationSchema,
});
export type LedgerNetworkResponse = z.infer<typeof LedgerNetworkResponseSchema>;

export const ConnectorCatalogItemSchema = z.object({
  institution_id: z.string(),
  display_name: z.string(),
  monogram_key: z.string(),
  supported_modes: z.array(z.string()).optional(),
  tier_a_modes: z.array(z.string()).optional(),
  tier_b_modes: z.array(z.string()).optional(),
  tier_c_modes: z.array(z.string()).optional(),
  allowed_domains: z.array(z.string()).optional(),
  export_instructions: z.string(),
});
export type ConnectorCatalogItem = z.infer<typeof ConnectorCatalogItemSchema>;

export const ConnectorCatalogResponseSchema = z.object({
  institutions: z.array(ConnectorCatalogItemSchema),
});

export const ConnectionStatusSchema = z.enum([
  'healthy',
  'syncing',
  'needs_reauth',
  'rate_limited',
  'circuit_open',
  'error',
  'paused',
  'archived',
]);
export type ConnectionStatus = z.infer<typeof ConnectionStatusSchema>;

export const ConnectionDTOSchema = z.object({
  id: z.string(),
  institution_id: z.string(),
  connector_type: z.string(),
  display_name: z.string(),
  logo_data_url: z.string().nullable().optional(),
  status: ConnectionStatusSchema,
  status_message: z.string().nullable().optional(),
  last_synced_at: z.string().nullable(),
  consent_expires_at: z.string().nullable().optional(),
  account_count: z.number().int(),
});
export type ConnectionDTO = z.infer<typeof ConnectionDTOSchema>;

export const ConnectionsListResponseSchema = z.object({
  connections: z.array(ConnectionDTOSchema),
});

export const ConnectionCreateResponseSchema = z.object({
  connection: ConnectionDTOSchema,
});

export const SyncRunResponseSchema = z.object({
  sync_run_id: z.string(),
  status: z.string(),
  accounts_updated: z.number().int(),
  txns_added: z.number().int(),
  quarantined_txns: z.number().int(),
});
export type SyncRunResponse = z.infer<typeof SyncRunResponseSchema>;

export const FlexBudgetCategorySchema = z.object({
  category_id: z.string(),
  category_name: z.string(),
  target_minor: z.number().int(),
  spent_minor: z.number().int(),
  remaining_minor: z.number().int(),
});

export const FlexBudgetBucketSchema = z.object({
  bucket: z.enum(['fixed', 'non_monthly', 'flexible']),
  label: z.string(),
  target_minor: z.number().int(),
  spent_minor: z.number().int(),
  remaining_minor: z.number().int(),
  pace_status: z.enum(['on_track', 'ahead', 'over']),
  categories: z.array(FlexBudgetCategorySchema),
});

export const FlexBudgetResponseSchema = z.object({
  month: z.string(),
  period: z.enum(['monthly', 'quarterly', 'annual']).optional(),
  period_label: z.string().optional(),
  scope: ViewScopeSchema,
  days_in_month: z.number().int(),
  day_of_month: z.number().int(),
  expected_pace_bps: z.number().int(),
  expected_income_minor: z.number().int(),
  actual_income_minor: z.number().int(),
  total_budgeted_minor: z.number().int(),
  total_spent_minor: z.number().int(),
  flexible_target_minor: z.number().int(),
  flexible_spent_minor: z.number().int(),
  safe_to_spend_minor: z.number().int(),
  buckets: z.array(FlexBudgetBucketSchema),
});
export type FlexBudgetResponse = z.infer<typeof FlexBudgetResponseSchema>;

export const CategorizationRuleDTOSchema = z.object({
  id: z.string(),
  name: z.string(),
  priority: z.number().int(),
  match_field: z.enum(['merchant', 'description', 'any']),
  match_operator: z.enum(['contains', 'equals', 'prefix', 'regex']),
  match_value: z.string(),
  account_id: z.string().nullable().optional(),
  match_field_2: z.enum(['merchant', 'description', 'any']).nullable().optional(),
  match_operator_2: z.enum(['contains', 'equals', 'prefix', 'regex']).nullable().optional(),
  match_value_2: z.string().nullable().optional(),
  match_combinator: z.enum(['AND', 'OR']).nullable().optional(),
  amount_direction: z.enum(['inflow', 'outflow']).nullable().optional(),
  assign_category_id: z.string().nullable(),
  assign_merchant_name: z.string().nullable(),
  mark_as_transfer: z.boolean(),
  is_active: z.boolean(),
  stop_processing: z.boolean().optional(),
});
export type CategorizationRuleDTO = z.infer<typeof CategorizationRuleDTOSchema>;

export const RulesListResponseSchema = z.object({
  rules: z.array(CategorizationRuleDTOSchema),
});

export const ApplyRulesResponseSchema = z.object({
  matched_count: z.number().int(),
  updated_count: z.number().int(),
  dry_run: z.boolean(),
});

export const RulePreviewSampleSchema = z.object({
  id: z.string(),
  posted_date: z.string(),
  merchant: z.string(),
  description: z.string(),
  amount_minor: z.number().int(),
  current_category_name: z.string(),
  new_category_name: z.string(),
  will_change: z.boolean(),
});
export type RulePreviewSample = z.infer<typeof RulePreviewSampleSchema>;

export const RulePreviewResponseSchema = z.object({
  matched_count: z.number().int(),
  would_update_count: z.number().int(),
  already_matching_count: z.number().int(),
  sample_matches: z.array(RulePreviewSampleSchema),
});
export type RulePreviewResponse = z.infer<typeof RulePreviewResponseSchema>;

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

export const VaultUserPickerItemSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  role: z.string(),
  avatar_color: z.string().nullable().optional(),
});
export type VaultUserPickerItem = z.infer<typeof VaultUserPickerItemSchema>;

export const VaultUsersResponseSchema = z.object({
  users: z.array(VaultUserPickerItemSchema),
});

export const HouseholdMemberDTOSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  email: z.string(),
  role: z.string(),
  birth_year: z.number().int().nullable().optional(),
  age: z.number().int().nullable().optional(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
  employment_status: z.string().nullable().optional(),
  employer_name: z.string().nullable().optional(),
  job_title: z.string().nullable().optional(),
  annual_compensation_minor: z.number().int().nullable().optional(),
  target_retirement_age: z.number().int().nullable().optional(),
  notes: z.string().nullable().optional(),
  created_at: z.string().optional(),
});
export type HouseholdMemberDTO = z.infer<typeof HouseholdMemberDTOSchema>;

export const HouseholdSummaryResponseSchema = z.object({
  household: HouseholdDTOSchema,
  active_user_id: z.string(),
  members: z.array(HouseholdMemberDTOSchema),
  policy: z.object({
    default_visibility: z.string(),
    joint_in_individual_views: z.string(),
  }),
});
export type HouseholdSummaryResponse = z.infer<typeof HouseholdSummaryResponseSchema>;

export const AddHouseholdMemberResponseSchema = z.object({
  member: HouseholdMemberDTOSchema,
});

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

export const DeploymentStatusResponseSchema = z.object({
  version: z.string(),
  deployment_mode: z.enum(['local', 'remote']),
  remote_proxy: z.enum(['none', 'tailscale_serve', 'cloudflare_access']),
  public_origin: z.string().nullable(),
  tls_active: z.boolean(),
  idle_timeout_seconds: z.number().int(),
});
export type DeploymentStatusResponse = z.infer<typeof DeploymentStatusResponseSchema>;

export const BackupVerifyResponseSchema = z.object({
  valid: z.boolean(),
  format_version: z.string(),
  created_at: z.string(),
  db_sha256: z.string(),
  db_size_bytes: z.number().int(),
});
export type BackupVerifyResponse = z.infer<typeof BackupVerifyResponseSchema>;

export const PartnerAgeSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
  birth_year: z.number().int().nullable(),
  age: z.number().int().nullable(),
});

export const DependentSchema = z.object({
  id: z.string().optional(),
  name: z.string(),
  birth_year: z.number().int(),
  age: z.number().int().optional(),
  relationship: z.string().default('child'),
});

export const DemographicsResponseSchema = z.object({
  household_id: z.string(),
  partner_ages: z.array(PartnerAgeSchema),
  dependents: z.array(DependentSchema),
});
export type DemographicsResponse = z.infer<typeof DemographicsResponseSchema>;

export const TaxProfileSchema = z.object({
  tax_year: z.number().int(),
  filing_status: z.string(),
  state: z.string(),
  dependents_count: z.number().int(),
  other_income_minor: z.number().int(),
  itemized_deductions_minor: z.number().int(),
  prior_year_fed_tax_minor: z.number().int(),
  prior_year_ca_tax_minor: z.number().int(),
  quarterly_payments_made_minor: z.number().int(),
});
export type TaxProfile = z.infer<typeof TaxProfileSchema>;

export const PaystubBreakdownSchema = z.object({
  earnings_items: z.array(z.object({
    label: z.string(),
    hours_decimal: z.string().nullable().optional(),
    amount_minor: z.number().int(),
    category: z.string().optional(),
  })).default([]),
  deduction_items: z.array(z.object({
    label: z.string(),
    employee_minor: z.number().int(),
    employer_minor: z.number().int().default(0),
    category: z.string().optional(),
  })).default([]),
  tax_items: z.array(z.object({
    label: z.string(),
    amount_minor: z.number().int(),
    category: z.string().optional(),
  })).default([]),
});
export type PaystubBreakdown = z.infer<typeof PaystubBreakdownSchema>;

export const PaystubSnapshotDTOSchema = z.object({
  id: z.string(),
  partner_user_id: z.string(),
  partner_name: z.string().optional(),
  source_type: z.string(),
  employer_name: z.string().nullable(),
  pay_date: z.string(),
  tax_year: z.number().int().nullable().optional(),
  is_full_year_summary: z.boolean().optional(),
  total_hours_decimal: z.string().nullable().optional(),
  ytd_gross_minor: z.number().int(),
  ytd_fed_withheld_minor: z.number().int(),
  ytd_ca_withheld_minor: z.number().int(),
  ytd_pretax_401k_minor: z.number().int(),
  ytd_pretax_hsa_minor: z.number().int(),
  ytd_529_minor: z.number().int(),
  ytd_regular_minor: z.number().int().optional(),
  ytd_bonus_minor: z.number().int().optional(),
  ytd_rsu_minor: z.number().int().optional(),
  ytd_hsa_er_seed_minor: z.number().int().optional(),
  ytd_imputed_minor: z.number().int().optional(),
  ytd_employer_401k_match_minor: z.number().int().optional(),
  ytd_aftertax_401k_minor: z.number().int().optional(),
  ytd_pretax_health_fsa_minor: z.number().int().optional(),
  ytd_rsu_offset_minor: z.number().int().optional(),
  ytd_medicare_withheld_minor: z.number().int().optional(),
  ytd_ss_withheld_minor: z.number().int().optional(),
  ytd_ca_vpdi_withheld_minor: z.number().int().optional(),
  breakdown: PaystubBreakdownSchema.nullable().optional(),
  pay_periods_per_year: z.number().int(),
  periods_elapsed: z.number().int(),
});
export type PaystubSnapshotDTO = z.infer<typeof PaystubSnapshotDTOSchema>;

export const PaystubsListResponseSchema = z.object({
  paystubs: z.array(PaystubSnapshotDTOSchema),
});

export const PaystubIngestResponseSchema = z.object({
  paystub: PaystubSnapshotDTOSchema,
  extracted_fields: z.array(z.string()),
  matched_lines: z.array(z.object({
    field: z.string(),
    label: z.string(),
    raw_line: z.string(),
    value_minor: z.number().int(),
  })).optional(),
  raw_line_count: z.number().int().optional(),
  warnings: z.array(z.string()),
});

export const QuarterlyTaxPaymentSchema = z.object({
  quarter: z.string(),
  due_date: z.string(),
  recommended_payment_minor: z.number().int(),
});

export const TaxJurisdictionSummarySchema = z.object({
  label: z.string(),
  state_code: z.string().optional(),
  period_label: z.string(),
  taxable_income_minor: z.number().int(),
  estimated_tax_minor: z.number().int(),
  taxes_paid_minor: z.number().int(),
  effective_rate_bps: z.number().int(),
  balance_due_minor: z.number().int(),
  next_due_date: z.string(),
});

export const TaxEstimateResponseSchema = z.object({
  status: z.enum(['ok', 'ready', 'needs_setup']).optional(),
  missing: z.array(z.string()).optional(),
  tax_year: z.number().int(),
  filing_status: z.string(),
  state: z.union([z.string(), TaxJurisdictionSummarySchema]),
  annualized_gross_minor: z.number().int(),
  pretax_deductions_minor: z.number().int(),
  agi_minor: z.number().int(),
  fed_taxable_income_minor: z.number().int(),
  ca_taxable_income_minor: z.number().int(),
  fed_liability_minor: z.number().int(),
  ca_liability_minor: z.number().int(),
  total_liability_minor: z.number().int(),
  projected_fed_withheld_minor: z.number().int(),
  projected_ca_withheld_minor: z.number().int(),
  projected_total_withheld_minor: z.number().int(),
  net_balance_due_minor: z.number().int(),
  safe_harbor_target_minor: z.number().int(),
  safe_harbor_gap_minor: z.number().int(),
  quarterly_schedule: z.array(QuarterlyTaxPaymentSchema),
  pretax_health_fsa_minor: z.number().int().optional(),
  employer_401k_match_minor: z.number().int().optional(),
  aftertax_401k_minor: z.number().int().optional(),
  ss_liability_minor: z.number().int().optional(),
  medicare_liability_minor: z.number().int().optional(),
  additional_medicare_minor: z.number().int().optional(),
  ca_vpdi_withheld_minor: z.number().int().optional(),
  fica_total_withheld_minor: z.number().int().optional(),
  fica_total_liability_minor: z.number().int().optional(),
  federal: TaxJurisdictionSummarySchema.optional(),
  filed_return: z.lazy(() => TaxFiledReturnSchema).nullable().optional(),
});
export type TaxEstimateResponse = z.infer<typeof TaxEstimateResponseSchema>;

export const TaxSubDocumentSchema = z
  .object({
    sub_doc_id: z.string(),
    form_type: z.string(),
    category_group: z.string().default('summary'),
    title: z.string(),
    issuer: z.string().nullable().optional(),
    page_start: z.number().int(),
    page_end: z.number().int(),
    page_count: z.number().int().optional(),
    citation_label: z.string(),
    key_metrics: z
      .record(z.string(), z.union([z.number(), z.string(), z.null()]))
      .default({}),
    excerpt: z.string().default(''),
  })
  .passthrough();
export type TaxSubDocument = z.infer<typeof TaxSubDocumentSchema>;

export const TaxPacketInsightSchema = z
  .object({
    id: z.string(),
    title: z.string(),
    detail: z.string(),
    tone: z.enum(['info', 'positive', 'warning']).or(z.string()).default('info'),
    citation_label: z.string().nullable().optional(),
    sub_doc_id: z.string().nullable().optional(),
    page_start: z.number().int().nullable().optional(),
  })
  .passthrough();
export type TaxPacketInsight = z.infer<typeof TaxPacketInsightSchema>;

export const TaxPacketActualsSchema = z
  .object({
    fed_wages_minor: z.number().int().nullable().optional(),
    fed_agi_minor: z.number().int().nullable().optional(),
    fed_deduction_minor: z.number().int().nullable().optional(),
    fed_taxable_income_minor: z.number().int().nullable().optional(),
    fed_total_tax_minor: z.number().int().nullable().optional(),
    fed_withheld_minor: z.number().int().nullable().optional(),
    fed_estimated_paid_minor: z.number().int().nullable().optional(),
    fed_refund_minor: z.number().int().nullable().optional(),
    fed_owed_minor: z.number().int().nullable().optional(),
    fed_effective_rate_bps: z.number().int().nullable().optional(),
    ca_agi_minor: z.number().int().nullable().optional(),
    ca_taxable_income_minor: z.number().int().nullable().optional(),
    ca_total_tax_minor: z.number().int().nullable().optional(),
    ca_withheld_minor: z.number().int().nullable().optional(),
    ca_refund_minor: z.number().int().nullable().optional(),
    ca_owed_minor: z.number().int().nullable().optional(),
    ca_effective_rate_bps: z.number().int().nullable().optional(),
    combined_effective_rate_bps: z.number().int().nullable().optional(),
    ordinary_dividends_minor: z.number().int().nullable().optional(),
    qualified_dividends_minor: z.number().int().nullable().optional(),
    taxable_interest_minor: z.number().int().nullable().optional(),
    net_capital_gain_minor: z.number().int().nullable().optional(),
    niit_minor: z.number().int().nullable().optional(),
    foreign_tax_credit_minor: z.number().int().nullable().optional(),
    mortgage_interest_minor: z.number().int().nullable().optional(),
    safe_harbor_fed_110_minor: z.number().int().nullable().optional(),
    safe_harbor_ca_110_minor: z.number().int().nullable().optional(),
  })
  .passthrough();
export type TaxPacketActuals = z.infer<typeof TaxPacketActualsSchema>;

export const TaxFiledReturnSchema = z
  .object({
    document_id: z.string(),
    document_title: z.string(),
    tax_year: z.number().int().nullable().optional(),
    page_count: z.number().int().default(0),
    actuals: TaxPacketActualsSchema.default({}),
    sub_documents: z.array(TaxSubDocumentSchema).default([]),
    insights: z.array(TaxPacketInsightSchema).default([]),
  })
  .passthrough();
export type TaxFiledReturn = z.infer<typeof TaxFiledReturnSchema>;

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

export const AccountAssumptionSchema = z.object({
  account_id: z.string(),
  account_name: z.string(),
  account_class: z.string(),
  expected_annual_return_bps: z.number().int(),
  monthly_contribution_minor: z.number().int(),
});

export const ProjectionAssumptionsResponseSchema = z.object({
  use_cashflow_savings: z.boolean().default(true),
  cashflow_scenario: z.enum(['low', 'typical', 'high']).default('typical'),
  use_unified_return: z.boolean().default(true),
  unified_return_bps: z.number().int().default(700),
  inflation_bps: z.number().int(),
  horizon_years: z.number().int(),
  account_assumptions: z.array(AccountAssumptionSchema),
});
export type ProjectionAssumptionsResponse = z.infer<typeof ProjectionAssumptionsResponseSchema>;

export const MilestoneDTOSchema = z.object({
  id: z.string(),
  title: z.string(),
  target_year: z.number().int(),
  category: z.string(),
  target_amount_minor: z.number().int(),
  impact_minor: z.number().int(),
  linked_person_name: z.string().nullable().optional(),
});
export type MilestoneDTO = z.infer<typeof MilestoneDTOSchema>;

export const MilestonesListResponseSchema = z.object({
  milestones: z.array(MilestoneDTOSchema),
});

export const ForecastMilestoneHitSchema = z.object({
  id: z.string(),
  title: z.string(),
  category: z.string(),
  target_amount_minor: z.number().int(),
  impact_minor: z.number().int(),
  funded: z.boolean(),
  gap_minor: z.number().int(),
});

export const ForecastPointSchema = z.object({
  year: z.number().int(),
  partner_ages: z.array(z.object({ name: z.string(), age: z.number().int().nullable() })),
  dependent_ages: z.array(z.object({ name: z.string(), age: z.number().int().nullable() })),
  nominal_net_worth_minor: z.number().int(),
  real_net_worth_minor: z.number().int(),
  milestones_hit: z.array(ForecastMilestoneHitSchema),
});
export type ForecastPoint = z.infer<typeof ForecastPointSchema>;

export const ForecastAssumptionsSummarySchema = z.object({
  use_cashflow_savings: z.boolean(),
  cashflow_scenario: z.enum(['low', 'typical', 'high']),
  effective_monthly_savings_minor: z.number().int(),
  cashflow_monthly_savings_low_minor: z.number().int(),
  cashflow_monthly_savings_typical_minor: z.number().int(),
  cashflow_monthly_savings_high_minor: z.number().int(),
  use_unified_return: z.boolean(),
  unified_return_bps: z.number().int(),
  inflation_bps: z.number().int(),
  horizon_years: z.number().int(),
});

export const UsBenchmarkSchema = z.object({
  age_bracket: z.string(),
  p50_minor: z.number().int(),
  p75_minor: z.number().int(),
  p90_minor: z.number().int(),
  p95_minor: z.number().int(),
  p99_minor: z.number().int(),
  current_percentile: z.number().int(),
  projected_percentile: z.number().int(),
  summary_label: z.string(),
  source: z.string(),
});
export type UsBenchmark = z.infer<typeof UsBenchmarkSchema>;

export const EnrichedMilestoneSummarySchema = z.object({
  id: z.string(),
  title: z.string(),
  category: z.string(),
  target_year: z.number().int(),
  target_amount_minor: z.number().int(),
  impact_minor: z.number().int(),
  linked_person_name: z.string().nullable().optional(),
  progress_bps: z.number().int(),
  years_remaining: z.number().int(),
  projected_hit_year: z.number().int().nullable(),
  years_ahead_or_behind: z.number().int().nullable(),
  extra_monthly_needed_minor: z.number().int(),
  funded: z.boolean(),
  gap_minor: z.number().int(),
});
export type EnrichedMilestoneSummary = z.infer<typeof EnrichedMilestoneSummarySchema>;

export const ForecastResponseSchema = z.object({
  status: z.enum(['ok', 'ready', 'needs_setup']).optional(),
  missing: z.array(z.string()).optional(),
  scope: ViewScopeSchema,
  base_year: z.number().int(),
  horizon_years: z.number().int(),
  inflation_bps: z.number().int(),
  starting_net_worth_minor: z.number().int(),
  ending_nominal_net_worth_minor: z.number().int(),
  ending_real_net_worth_minor: z.number().int(),
  points: z.array(ForecastPointSchema),
  assumptions_summary: ForecastAssumptionsSummarySchema.optional(),
  us_benchmark: UsBenchmarkSchema.optional(),
  milestones_summary: z.array(EnrichedMilestoneSummarySchema).optional(),
});
export type ForecastResponse = z.infer<typeof ForecastResponseSchema>;

export const AdvisorRecommendationSchema = z.object({
  id: z.string(),
  pillar: z.enum(['portfolio', 'tax', 'cashflow', 'forecast']),
  severity: z.enum(['high', 'medium', 'low']),
  title: z.string(),
  rationale: z.string(),
  impact_estimate: z.string(),
  action_label: z.string(),
  action_url: z.string(),
  dismissed: z.boolean(),
});
export type AdvisorRecommendation = z.infer<typeof AdvisorRecommendationSchema>;

export const HealthPillarSchema = z.object({
  key: z.string(),
  label: z.string(),
  score: z.number().int(),
  max_score: z.number().int(),
  metric: z.string(),
  status: z.enum(['strong', 'fair', 'needs_attention']),
});
export type HealthPillar = z.infer<typeof HealthPillarSchema>;

export const HnwPercentileRungSchema = z
  .object({
    key: z.string().optional(),
    label: z.string(),
    percentile: z.number().optional(),
    threshold_minor: z.number().int(),
    reached: z.boolean().optional(),
  })
  .passthrough();
export type HnwPercentileRung = z.infer<typeof HnwPercentileRungSchema>;

export const HnwPositioningSchema = z
  .object({
    age_bracket: z.string().optional(),
    net_worth_minor: z.number().int().optional(),
    top_pct_label: z.string().nullable().optional(),
    hnw_tier: z.string().nullable().optional(),
    next_tier_label: z.string().nullable().optional(),
    next_tier_threshold_minor: z.number().int().nullable().optional(),
    gap_to_next_tier_minor: z.number().int().nullable().optional(),
    ladder: z.array(HnwPercentileRungSchema).default([]),
  })
  .passthrough();
export type HnwPositioning = z.infer<typeof HnwPositioningSchema>;

export const AdvisorLearningModuleSchema = z
  .object({
    id: z.string(),
    title: z.string(),
    category: z.string().optional(),
    summary: z.string().optional(),
    description: z.string().optional(),
    takeaways: z.array(z.string()).default([]),
    key_takeaways: z.array(z.string()).default([]),
    relevance_note: z.string().nullable().optional(),
  })
  .passthrough();
export type AdvisorLearningModule = z.infer<typeof AdvisorLearningModuleSchema>;

export const AdvisorRecommendationsResponseSchema = z.object({
  scope: ViewScopeSchema,
  generated_at: z.string(),
  disclaimer: z.string(),
  health_score: z.number().int().optional(),
  health_grade: z.string().optional(),
  health_pillars: z.array(HealthPillarSchema).optional(),
  hnw_positioning: HnwPositioningSchema.nullable().optional(),
  learning_modules: z.array(AdvisorLearningModuleSchema).optional(),
  summary_counts: z.object({
    high: z.number().int(),
    medium: z.number().int(),
    low: z.number().int(),
  }),
  recommendations: z.array(AdvisorRecommendationSchema),
});
export type AdvisorRecommendationsResponse = z.infer<typeof AdvisorRecommendationsResponseSchema>;

export const ImportPresetSchema = z.object({
  preset_id: z.string(),
  institution_id: z.string().nullable().optional(),
  display_name: z.string(),
  format: z.string().optional(),
  instructions: z.string().optional(),
});
export type ImportPreset = z.infer<typeof ImportPresetSchema>;

export const ImportPresetsResponseSchema = z.object({
  presets: z.array(ImportPresetSchema),
});

export const ImportPreviewRowSchema = z.object({
  posted_date: z.string(),
  description: z.string(),
  amount_minor: z.number().int(),
  is_duplicate: z.boolean(),
  is_transfer_candidate: z.boolean().optional(),
});

export const ImportPreviewResponseSchema = z.object({
  preview_token: z.string(),
  new_count: z.number().int(),
  duplicate_count: z.number().int(),
  transfer_candidate_count: z.number().int(),
  warnings: z.array(z.string()),
  sample_rows: z.array(ImportPreviewRowSchema),
});
export type ImportPreviewResponse = z.infer<typeof ImportPreviewResponseSchema>;

export const ImportCommitResponseSchema = z.object({
  batch_id: z.string(),
  inserted_count: z.number().int(),
  skipped_duplicate_count: z.number().int(),
});
export type ImportCommitResponse = z.infer<typeof ImportCommitResponseSchema>;

// --- v0.11.0 Universal Statement Scanner, Watch-Folder, Tabular Paystub & Cashflow Modeler ---

export const StatementKindSchema = z.enum(['bank', 'credit_card', 'portfolio']);
export type StatementKind = z.infer<typeof StatementKindSchema>;

export const StatementPreviewTransactionSchema = z.object({
  posted_date: z.string(),
  description: z.string(),
  amount_minor: z.number().int(),
  suggested_category: z.string().nullable().optional(),
  is_duplicate: z.boolean().default(false),
});

export const StatementPreviewHoldingSchema = z.object({
  symbol: z.string(),
  name: z.string().nullable().optional(),
  quantity_decimal: z.string(),
  unit_price_decimal: z.string().nullable().optional(),
  market_value_minor: z.number().int(),
  cost_basis_minor: z.number().int().nullable().optional(),
});

export const StatementDiagnosticsSchema = z.object({
  parser: z.string(),
  page_count: z.number().int().default(1),
  raw_line_count: z.number().int().default(0),
  extracted_tx_count: z.number().int().default(0),
  extracted_holding_count: z.number().int().default(0),
  warnings: z.array(z.string()).default([]),
});

export const StatementScanPreviewResponseSchema = z.object({
  preview_token: z.string(),
  filename: z.string(),
  statement_kind: StatementKindSchema,
  detected_institution: z.string().nullable().optional(),
  statement_date: z.string().nullable().optional(),
  ending_balance_minor: z.number().int().nullable().optional(),
  transactions: z.array(StatementPreviewTransactionSchema).default([]),
  holdings: z.array(StatementPreviewHoldingSchema).default([]),
  net_contributions_minor: z.number().int().default(0),
  diagnostics: StatementDiagnosticsSchema,
});
export type StatementScanPreviewResponse = z.infer<typeof StatementScanPreviewResponseSchema>;

export const StatementCommitResponseSchema = z.object({
  account_id: z.string(),
  inserted_txns: z.number().int(),
  skipped_duplicates: z.number().int(),
  updated_holdings: z.number().int(),
  ending_balance_minor: z.number().int().nullable().optional(),
});
export type StatementCommitResponse = z.infer<typeof StatementCommitResponseSchema>;

export const InboxConfigSchema = z.object({
  enabled: z.boolean(),
  watch_dir: z.string(),
  last_scanned_at: z.string().nullable().optional(),
});
export type InboxConfig = z.infer<typeof InboxConfigSchema>;

export const InboxPendingItemSchema = z.object({
  id: z.string(),
  filename: z.string(),
  file_sha256: z.string(),
  statement_kind: z.string(),
  detected_institution: z.string().nullable().optional(),
  extracted_tx_count: z.number().int(),
  extracted_holding_count: z.number().int(),
  ending_balance_minor: z.number().int().nullable().optional(),
  preview_token: z.string(),
  scanned_at: z.string(),
});
export type InboxPendingItem = z.infer<typeof InboxPendingItemSchema>;

export const InboxPendingResponseSchema = z.object({
  items: z.array(InboxPendingItemSchema),
});

export const PaystubMatchedLineSchema = z.object({
  field: z.string(),
  label: z.string(),
  raw_line: z.string(),
  value_minor: z.number().int(),
});

export const PaystubPreviewResponseSchema = z.object({
  employer_name: z.string().nullable().optional(),
  pay_date: z.string().nullable().optional(),
  tax_year: z.number().int().nullable().optional(),
  is_full_year_summary: z.boolean().optional(),
  total_hours_decimal: z.string().nullable().optional(),
  annualization_mode: z.enum(['ytd_as_is', 'annualize_regular']).optional(),
  ytd_gross_minor: z.number().int().nullable().optional(),
  ytd_fed_withheld_minor: z.number().int().nullable().optional(),
  ytd_ca_withheld_minor: z.number().int().nullable().optional(),
  ytd_pretax_401k_minor: z.number().int().nullable().optional(),
  ytd_pretax_hsa_minor: z.number().int().nullable().optional(),
  ytd_529_minor: z.number().int().nullable().optional(),
  ytd_regular_minor: z.number().int().optional(),
  ytd_bonus_minor: z.number().int().optional(),
  ytd_rsu_minor: z.number().int().optional(),
  ytd_hsa_er_seed_minor: z.number().int().optional(),
  ytd_imputed_minor: z.number().int().optional(),
  ytd_employer_401k_match_minor: z.number().int().optional(),
  ytd_aftertax_401k_minor: z.number().int().optional(),
  ytd_pretax_health_fsa_minor: z.number().int().optional(),
  ytd_rsu_offset_minor: z.number().int().optional(),
  ytd_medicare_withheld_minor: z.number().int().optional(),
  ytd_ss_withheld_minor: z.number().int().optional(),
  ytd_ca_vpdi_withheld_minor: z.number().int().optional(),
  breakdown: PaystubBreakdownSchema.nullable().optional(),
  extracted_fields: z.array(z.string()).default([]),
  matched_lines: z.array(PaystubMatchedLineSchema).default([]),
  raw_line_count: z.number().int().default(0),
  warnings: z.array(z.string()).default([]),
});
export type PaystubPreviewResponse = z.infer<typeof PaystubPreviewResponseSchema>;

export const CashflowIncomeStreamSchema = z.object({
  id: z.string(),
  name: z.string(),
  owner_user_id: z.string().nullable().optional(),
  cadence: z.enum(['monthly', 'biweekly', 'semi_monthly', 'annual']),
  amount_minor: z.number().int(),
  monthly_equivalent_minor: z.number().int().optional(),
  gross_monthly_minor: z.number().int().optional(),
  effective_tax_bps: z.number().int().optional(),
  pretax_deductions_monthly_minor: z.number().int().optional(),
  tax_monthly_minor: z.number().int().optional(),
  net_monthly_minor: z.number().int().optional(),
  is_pretax: z.boolean().default(false),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
  is_overridden: z.boolean().optional(),
});
export type CashflowIncomeStream = z.infer<typeof CashflowIncomeStreamSchema>;

export const CashflowInvestmentAllocationSchema = z.object({
  id: z.string(),
  label: z.string(),
  target_account_id: z.string().nullable().optional(),
  account_name: z.string().nullable().optional(),
  monthly_amount_minor: z.number().int(),
  source: z.enum(['post_tax_surplus', 'payroll_pretax', 'payroll_aftertax', 'employer_match', 'payroll_rsu']).default('post_tax_surplus'),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
  is_overridden: z.boolean().optional(),
});
export type CashflowInvestmentAllocation = z.infer<typeof CashflowInvestmentAllocationSchema>;

export const CashflowFixedExpenseSchema = z.object({
  id: z.string(),
  name: z.string(),
  category: z.string(),
  monthly_amount_minor: z.number().int(),
});
export type CashflowFixedExpense = z.infer<typeof CashflowFixedExpenseSchema>;

export const CashflowEverydayCategorySchema = z.object({
  name: z.string(),
  low_minor: z.number().int(),
  typical_minor: z.number().int(),
  high_minor: z.number().int(),
});

export const CashflowEverydayExpensesSchema = z.object({
  low_minor: z.number().int(),
  typical_minor: z.number().int(),
  high_minor: z.number().int(),
  categories: z.array(CashflowEverydayCategorySchema).default([]),
});

export const CashflowSporadicBucketSchema = z.object({
  id: z.string(),
  name: z.string(),
  annual_amount_minor: z.number().int(),
  monthly_reserve_minor: z.number().int().optional(),
});
export type CashflowSporadicBucket = z.infer<typeof CashflowSporadicBucketSchema>;

export const CashflowModelSummarySchema = z.object({
  monthly_income_minor: z.number().int(),
  monthly_gross_income_minor: z.number().int().optional(),
  monthly_tax_minor: z.number().int().optional(),
  monthly_net_income_minor: z.number().int().optional(),
  monthly_fixed_minor: z.number().int(),
  monthly_everyday_low_minor: z.number().int(),
  monthly_everyday_typical_minor: z.number().int(),
  monthly_everyday_high_minor: z.number().int(),
  monthly_sporadic_minor: z.number().int(),
  monthly_allocated_investments_minor: z.number().int().optional(),
  monthly_unallocated_cash_minor: z.number().int().optional(),
  projected_monthly_savings_low_minor: z.number().int(),
  projected_monthly_savings_typical_minor: z.number().int(),
  projected_monthly_savings_high_minor: z.number().int(),
  savings_rate_typical_bps: z.number().int(),
});

export const CashflowModelResponseSchema = z.object({
  scope: ViewScopeSchema,
  income_streams: z.array(CashflowIncomeStreamSchema),
  fixed_expenses: z.array(CashflowFixedExpenseSchema),
  everyday_expenses: CashflowEverydayExpensesSchema,
  sporadic_buckets: z.array(CashflowSporadicBucketSchema),
  investment_allocations: z.array(CashflowInvestmentAllocationSchema).default([]),
  summary: CashflowModelSummarySchema,
});
export type CashflowModelResponse = z.infer<typeof CashflowModelResponseSchema>;

// --- v0.14.0 Encrypted Document Vault, Versioned Notes & Local BM25 RAG ---

export const DocumentCategorySchema = z.enum([
  'paystubs_w2',
  'tax_returns',
  'bank_credit_statements',
  'portfolio_statements',
  'insurance_benefits',
  'other',
]);
export type DocumentCategory = z.infer<typeof DocumentCategorySchema>;

export const DirectiveTagSchema = z.enum([
  'general',
  'tax_hint',
  'cashflow_hint',
  'forecast_hint',
  'ignore_item',
]);
export type DirectiveTag = z.infer<typeof DirectiveTagSchema>;

export const DocumentNoteDTOSchema = z.object({
  id: z.string(),
  document_id: z.string(),
  author_user_id: z.string(),
  author_display_name: z.string().optional(),
  note_text: z.string(),
  directive_tag: DirectiveTagSchema,
  created_at: z.string(),
  updated_at: z.string(),
});
export type DocumentNoteDTO = z.infer<typeof DocumentNoteDTOSchema>;

export const VaultDocumentDTOSchema = z.object({
  id: z.string(),
  household_id: z.string(),
  owner_user_id: z.string(),
  owner_display_name: z.string().optional(),
  series_key: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string(),
  version_number: z.number().int(),
  filename: z.string(),
  file_ext: z.string(),
  sha256: z.string(),
  byte_size: z.number().int(),
  visibility: z.enum(['household', 'private']),
  structured_summary: z.record(z.string(), z.unknown()).nullable().optional(),
  raw_text_char_count: z.number().int().default(0),
  notes_count: z.number().int().default(0),
  notes: z.array(DocumentNoteDTOSchema).default([]),
  routed_targets: z.array(z.string()).default([]),
  pending_clarifications: z.array(z.string()).default([]),
  has_raw_file: z.boolean().optional(),
  duplicate: z.boolean().optional(),
  skipped: z.boolean().optional(),
  duplicate_reason: z.string().nullable().optional(),
  created_at: z.string(),
});
export type VaultDocumentDTO = z.infer<typeof VaultDocumentDTOSchema>;

export const DocumentsListResponseSchema = z.object({
  scope: ViewScopeSchema,
  documents: z.array(VaultDocumentDTOSchema),
});

export const DocumentCitationDTOSchema = z.object({
  document_id: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string(),
  version_number: z.number().int(),
  section_label: z.string(),
  citation_label: z.string().nullable().optional(),
  page_start: z.number().int().nullable().optional(),
  snippet: z.string(),
  score: z.number(),
  is_user_note: z.boolean(),
});
export const DocumentCitationSchema = DocumentCitationDTOSchema;
export type DocumentCitationDTO = z.infer<typeof DocumentCitationDTOSchema>;

export const DocumentAskResponseSchema = z.object({
  query: z.string(),
  scope: ViewScopeSchema,
  answer: z.string(),
  citations: z.array(DocumentCitationDTOSchema),
});
export type DocumentAskResponse = z.infer<typeof DocumentAskResponseSchema>;

export const BatchDocumentUploadResultSchema = z.object({
  filename: z.string(),
  status: z.enum(['uploaded', 'duplicate', 'error']),
  duplicate_reason: z.string().nullable().optional(),
  detected_category: DocumentCategorySchema.nullable().optional(),
  document: VaultDocumentDTOSchema.nullable().optional(),
  error: z.string().nullable().optional(),
});

export const BatchDocumentUploadResponseSchema = z.object({
  total: z.number().int(),
  succeeded: z.number().int(),
  skipped_duplicates: z.number().int().optional(),
  failed: z.number().int(),
  results: z.array(BatchDocumentUploadResultSchema),
});
export type BatchDocumentUploadResponse = z.infer<typeof BatchDocumentUploadResponseSchema>;

export const DocumentPreviewResponseSchema = z.object({
  id: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string().nullable().optional(),
  version_number: z.number().int(),
  filename: z.string(),
  file_ext: z.string(),
  byte_size: z.number().int(),
  visibility: z.enum(['household', 'private']),
  has_raw_file: z.boolean(),
  mime_type: z.string().nullable().optional(),
  structured_summary: z.record(z.string(), z.unknown()).nullable().optional(),
  notes: z.array(DocumentNoteDTOSchema).default([]),
  chunks: z.array(z.object({
    chunk_index: z.number().int(),
    source_type: z.string(),
    section_label: z.string(),
    content: z.string(),
  })).default([]),
});
export type DocumentPreviewResponse = z.infer<typeof DocumentPreviewResponseSchema>;

export const ReanalyzeDocumentResultSchema = z.object({
  document_id: z.string(),
  title: z.string(),
  category: z.string(),
  routed_targets: z.array(z.string()).default([]),
  pending_clarifications: z.array(z.string()).default([]),
  status: z.enum(['ok', 'error']),
  error: z.string().nullable().optional(),
});

export const ReanalyzeDocumentsResponseSchema = z.object({
  scanned: z.number().int(),
  updated: z.number().int(),
  routed_counts: z.object({
    tax: z.number().int().default(0),
    cashflow: z.number().int().default(0),
    portfolio: z.number().int().default(0),
    transactions: z.number().int().default(0),
    forecast: z.number().int().default(0),
  }),
  results: z.array(ReanalyzeDocumentResultSchema).default([]),
});
export type ReanalyzeDocumentsResponse = z.infer<typeof ReanalyzeDocumentsResponseSchema>;

// --- v1.0.0 Upcoming Events & Deadlines ---

export const UpcomingEventSchema = z.object({
  id: z.string(),
  kind: z.enum(['tax_deadline', 'milestone', 'sync_alert', 'bill_due']),
  title: z.string(),
  due_date: z.string(),
  month_label: z.string(),
  day_label: z.string(),
  days_until: z.number().int(),
  amount_minor: z.number().int().nullable().optional(),
  severity: z.enum(['high', 'medium', 'low']),
  action_url: z.string(),
});
export type UpcomingEvent = z.infer<typeof UpcomingEventSchema>;

export const UpcomingEventsResponseSchema = z.object({
  scope: ViewScopeSchema,
  events: z.array(UpcomingEventSchema),
});
export type UpcomingEventsResponse = z.infer<typeof UpcomingEventsResponseSchema>;

// --- v1.2.0 Pending Actions & Household Expectation Validator ---

export const PendingActionSchema = z.object({
  id: z.string(),
  kind: z.enum(['clarification', 'expectation']),
  severity: z.enum(['high', 'medium']),
  title: z.string(),
  description: z.string(),
  cta_label: z.string(),
  action_route: z.string(),
  document_id: z.string().nullable().optional(),
});
export type PendingAction = z.infer<typeof PendingActionSchema>;

export const PendingActionsResponseSchema = z.object({
  scope: ViewScopeSchema,
  actions: z.array(PendingActionSchema),
});
export type PendingActionsResponse = z.infer<typeof PendingActionsResponseSchema>;

// --- v1.3.0 12-Month Calendar, Annual Goals, Insurance/Estate & Wealth Strategies ---

export const CalendarEventItemSchema = z.object({
  id: z.string(),
  title: z.string(),
  event_date: z.string(),
  category: z.string(),
  source: z.string(),
  amount_minor: z.number().int().nullable().optional(),
  action_route: z.string().nullable().optional(),
});
export type CalendarEventItem = z.infer<typeof CalendarEventItemSchema>;

export const CalendarMonthSchema = z.object({
  month: z.number().int(),
  month_name: z.string(),
  events: z.array(CalendarEventItemSchema),
});

export const AnnualCalendarResponseSchema = z.object({
  year: z.number().int(),
  scope: ViewScopeSchema,
  months: z.array(CalendarMonthSchema),
});
export type AnnualCalendarResponse = z.infer<typeof AnnualCalendarResponseSchema>;

export const GoalMemberBreakdownSchema = z
  .object({
    user_id: z.string().optional(),
    display_name: z.string().optional(),
    name: z.string().optional(),
    age: z.number().int().nullable().optional(),
    limit_402g_minor: z.number().int().nullable().optional(),
    limit_415c_minor: z.number().int().nullable().optional(),
    limit_ira_minor: z.number().int().nullable().optional(),
    contributed_minor: z.number().int().default(0),
    target_minor: z.number().int().default(0),
    eligible: z.boolean().optional(),
    eligibility_note: z.string().nullable().optional(),
    note: z.string().nullable().optional(),
  })
  .passthrough();
export type GoalMemberBreakdown = z.infer<typeof GoalMemberBreakdownSchema>;

export const AnnualGoalItemSchema = z.object({
  id: z.string(),
  key: z.string(),
  title: z.string(),
  category: z.string(),
  target_minor: z.number().int(),
  contributed_minor: z.number().int(),
  remaining_minor: z.number().int(),
  progress_bps: z.number().int(),
  monthly_pace_needed_minor: z.number().int(),
  is_auto_fed: z.boolean(),
  is_custom: z.boolean(),
  member_breakdown: z.array(GoalMemberBreakdownSchema).optional(),
});
export type AnnualGoalItem = z.infer<typeof AnnualGoalItemSchema>;

export const AnnualGoalsResponseSchema = z.object({
  year: z.number().int(),
  scope: ViewScopeSchema,
  goals: z.array(AnnualGoalItemSchema),
});
export type AnnualGoalsResponse = z.infer<typeof AnnualGoalsResponseSchema>;

export const InsurancePolicySchema = z.object({
  id: z.string(),
  policy_type: z.string(),
  label: z.string(),
  provider: z.string().nullable().optional(),
  coverage_minor: z.number().int(),
  annual_premium_minor: z.number().int(),
  renewal_date: z.string().nullable().optional(),
  status: z.enum(['active', 'renewing_soon', 'coverage_gap']),
  document_id: z.string().nullable().optional(),
});
export type InsurancePolicy = z.infer<typeof InsurancePolicySchema>;

export const EstateChecklistItemSchema = z.object({
  item_key: z.string(),
  title: z.string(),
  status: z.enum(['complete', 'in_progress', 'missing']),
  document_id: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
});
export type EstateChecklistItem = z.infer<typeof EstateChecklistItemSchema>;

export const EstateReadinessResponseSchema = z.object({
  scope: ViewScopeSchema,
  policies: z.array(InsurancePolicySchema),
  checklist: z.array(EstateChecklistItemSchema),
});
export type EstateReadinessResponse = z.infer<typeof EstateReadinessResponseSchema>;

export const WealthStrategySchema = z.object({
  id: z.string(),
  title: z.string(),
  pillar: z.string(),
  applicable: z.boolean(),
  impact_minor: z.number().int(),
  status: z.enum(['recommended', 'in_progress', 'completed', 'dismissed']),
  summary: z.string(),
  steps: z.array(z.string()),
  action_route: z.string(),
});
export type WealthStrategy = z.infer<typeof WealthStrategySchema>;

export const WealthStrategiesResponseSchema = z.object({
  scope: ViewScopeSchema,
  strategies: z.array(WealthStrategySchema),
});
export type WealthStrategiesResponse = z.infer<typeof WealthStrategiesResponseSchema>;

// --- v1.6.0 Cashflow Actuals Suggestion ---

export const CashflowActualsCategorySchema = z.object({
  name: z.string(),
  low_minor: z.number().int(),
  typical_minor: z.number().int(),
  high_minor: z.number().int(),
});
export type CashflowActualsCategory = z.infer<typeof CashflowActualsCategorySchema>;

export const CashflowRecurringCandidateSchema = z.object({
  name: z.string(),
  category: z.string(),
  monthly_amount_minor: z.number().int(),
  occurrences: z.number().int(),
});
export type CashflowRecurringCandidate = z.infer<typeof CashflowRecurringCandidateSchema>;

export const InferredInvestmentFlowSchema = z.object({
  target_account_id: z.string(),
  account_name: z.string(),
  institution_id: z.string().nullable().optional(),
  monthly_amount_minor: z.number().int(),
  source: z.enum(['post_tax_surplus', 'payroll_pretax', 'payroll_aftertax', 'employer_match', 'payroll_rsu']).default('post_tax_surplus'),
  basis_label: z.string(),
});
export type InferredInvestmentFlow = z.infer<typeof InferredInvestmentFlowSchema>;

export const CashflowActualsSuggestionResponseSchema = z.object({
  scope: ViewScopeSchema.optional(),
  months_analyzed: z.number().int(),
  transaction_count: z.number().int(),
  date_range_start: z.string().nullable().optional(),
  date_range_end: z.string().nullable().optional(),
  monthly_low_minor: z.number().int(),
  monthly_typical_minor: z.number().int(),
  monthly_high_minor: z.number().int(),
  categories: z.array(CashflowActualsCategorySchema).default([]),
  recurring_candidates: z.array(CashflowRecurringCandidateSchema).default([]),
  inferred_investment_flows: z.array(InferredInvestmentFlowSchema).default([]),
});
export type CashflowActualsSuggestionResponse = z.infer<typeof CashflowActualsSuggestionResponseSchema>;

// --- v1.6.2 Create & Link Account from Document ---

export const CreateAndLinkAccountResponseSchema = z.object({
  account: z.object({
    id: z.string(),
    name: z.string(),
    account_class: z.string(),
    institution_id: z.string(),
    mask_last4: z.string().nullable().optional(),
  }),
  reanalyze: ReanalyzeDocumentsResponseSchema,
});
export type CreateAndLinkAccountResponse = z.infer<typeof CreateAndLinkAccountResponseSchema>;

// --- v1.9.0 Plaid Link & Account Reconciliation ---

export const PlaidConfigSchema = z.object({
  configured: z.boolean(),
  env: z.enum(['sandbox', 'production']).default('sandbox'),
  client_id_masked: z.string().nullable().optional(),
  owner_display_name: z.string().nullable().optional(),
  has_sandbox_secret: z.boolean().optional(),
  has_production_secret: z.boolean().optional(),
  item_count: z.number().int().default(0),
  max_trial_items: z.number().int().default(10),
});
export type PlaidConfig = z.infer<typeof PlaidConfigSchema>;

export const PlaidLinkTokenResponseSchema = z.object({
  link_token: z.string(),
  expiration: z.string().nullable().optional(),
  env: z.enum(['sandbox', 'production']).optional(),
});
export type PlaidLinkTokenResponse = z.infer<typeof PlaidLinkTokenResponseSchema>;

export const PlaidDiscoveredAccountSchema = z.object({
  plaid_account_id: z.string(),
  name: z.string(),
  official_name: z.string().nullable().optional(),
  mask_last4: z.string().nullable().optional(),
  account_class: z.string(),
  subtype: z.string().nullable().optional(),
  balance_minor: z.number().int(),
  currency: z.string().default('USD'),
  suggested_existing_account_id: z.string().nullable().optional(),
  suggested_existing_account_name: z.string().nullable().optional(),
});
export type PlaidDiscoveredAccount = z.infer<typeof PlaidDiscoveredAccountSchema>;

export const PlaidExchangeResponseSchema = z.object({
  connection: ConnectionDTOSchema,
  discovered_accounts: z.array(PlaidDiscoveredAccountSchema),
});
export type PlaidExchangeResponse = z.infer<typeof PlaidExchangeResponseSchema>;

export const PlaidFinalizeResponseSchema = z.object({
  linked_count: z.number().int(),
  created_count: z.number().int(),
  sync_result: SyncRunResponseSchema.optional(),
});
export type PlaidFinalizeResponse = z.infer<typeof PlaidFinalizeResponseSchema>;

// --- v2.2.0 Plaid Recurring Streams ---

export const PlaidRecurringStreamSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  plaid_stream_id: z.string().optional(),
  direction: z.enum(['inflow', 'outflow']),
  merchant_name: z.string(),
  description: z.string().optional(),
  category_name: z.string().optional(),
  frequency: z.string(),
  average_amount_minor: z.number().int(),
  last_amount_minor: z.number().int().optional(),
  predicted_next_date: z.string().nullable().optional(),
  is_active: z.boolean().default(true),
  status: z.string().optional(),
});
export type PlaidRecurringStream = z.infer<typeof PlaidRecurringStreamSchema>;

export const CashflowRecurringResponseSchema = z.object({
  scope: ViewScopeSchema.optional(),
  inflows: z.array(PlaidRecurringStreamSchema).default([]),
  outflows: z.array(PlaidRecurringStreamSchema).default([]),
  monthly_recurring_outflow_minor: z.number().int().default(0),
  monthly_recurring_inflow_minor: z.number().int().default(0),
});
export type CashflowRecurringResponse = z.infer<typeof CashflowRecurringResponseSchema>;

// --- v2.3.0 Portfolio Market History Backfill ---

export const PortfolioBackfillResponseSchema = z.object({
  accounts_backfilled: z.number().int(),
  snapshots_written: z.number().int(),
  tickers_priced: z.number().int(),
});
export type PortfolioBackfillResponse = z.infer<typeof PortfolioBackfillResponseSchema>;

// --- v2.15.0 Cashflow Data Health & Integrity Audit ---

export const CashflowAuditFlagSchema = z.object({
  code: z.string(),
  severity: z.enum(['warning', 'info']),
  title: z.string(),
  detail: z.string(),
  amount_minor: z.number().int().nullable(),
  count: z.number().int().nullable(),
  action_route: z.string(),
  action_label: z.string(),
});
export type CashflowAuditFlag = z.infer<typeof CashflowAuditFlagSchema>;

export const CashflowAuditResponseSchema = z.object({
  scope: ViewScopeSchema,
  month: z.string(),
  period_start: z.string(),
  period_end: z.string(),
  status: z.enum(['healthy', 'attention']),
  checks_passed: z.number().int(),
  checks_total: z.number().int(),
  flags: z.array(CashflowAuditFlagSchema),
});
export type CashflowAuditResponse = z.infer<typeof CashflowAuditResponseSchema>;

// --- v2.17.0 YTD Summary Monthly Modeling & Source Citations ---

export const YtdModelIncomeItemSchema = z.object({
  name: z.string(),
  kind: z.string().optional(),
  cadence: z.enum(['monthly', 'biweekly', 'semi_monthly', 'annual']).default('monthly'),
  monthly_amount_minor: z.number().int(),
  effective_tax_bps: z.number().int().default(0),
  ytd_total_minor: z.number().int().default(0),
  elapsed_months: z.number().int().default(1),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
  basis_label: z.string().default(''),
});

export const YtdModelContributionItemSchema = z.object({
  label: z.string(),
  source: CashflowInvestmentAllocationSchema.shape.source,
  monthly_amount_minor: z.number().int(),
  target_account_id: z.string().nullable().optional(),
  account_name: z.string().nullable().optional(),
  target_account_name: z.string().nullable().optional(),
  ytd_total_minor: z.number().int().default(0),
  elapsed_months: z.number().int().default(1),
  source_document_id: z.string().nullable().optional(),
  source_document_title: z.string().nullable().optional(),
  basis_label: z.string().default(''),
});

export const YtdModelSourceDocSchema = z.object({
  document_id: z.string(),
  title: z.string(),
  pay_date: z.string().nullable().optional(),
  tax_year: z.number().int().nullable().optional(),
  elapsed_months: z.number().int().default(1),
});

export const YtdModelTaxSummarySchema = z
  .object({
    total_tax_minor: z.number().int().default(0),
    effective_tax_bps: z.number().int().default(0),
  })
  .passthrough();

export const YtdModelSuggestionsResponseSchema = z.object({
  scope: ViewScopeSchema.optional(),
  income_items: z.array(YtdModelIncomeItemSchema).default([]),
  contribution_items: z.array(YtdModelContributionItemSchema).default([]),
  sources: z.array(YtdModelSourceDocSchema).default([]),
  tax_summary: YtdModelTaxSummarySchema.nullable().optional(),
});
export type YtdModelSuggestionsResponse = z.infer<typeof YtdModelSuggestionsResponseSchema>;

// --- v2.22.0 Multi-Bureau Credit Rating & Per-Profile Checklist ---

export const CreditBureauSchema = z.enum(['experian', 'equifax', 'transunion']);
export type CreditBureau = z.infer<typeof CreditBureauSchema>;

export const CreditScoreRecordSchema = z
  .object({
    id: z.string(),
    user_id: z.string().optional(),
    bureau: CreditBureauSchema,
    score: z.number().int(),
    score_model: z.string().default('FICO Score 8'),
    as_of_date: z.string(),
    utilization_bps: z.number().int().default(0),
    on_time_payment_bps: z.number().int().default(10000),
    derogatory_marks: z.number().int().default(0),
    hard_inquiries: z.number().int().default(0),
    notes: z.string().nullable().optional(),
  })
  .passthrough();
export type CreditScoreRecord = z.infer<typeof CreditScoreRecordSchema>;

export const CreditReportAccountSchema = z
  .object({
    id: z.string(),
    user_id: z.string().optional(),
    bureau: CreditBureauSchema,
    creditor_name: z.string(),
    account_type: z.string(),
    last4: z.string().nullable().optional(),
    reported_balance_minor: z.number().int(),
    credit_limit_minor: z.number().int().default(0),
    status: z.string().default('open'),
    opened_date: z.string().nullable().optional(),
    linked_account_id: z.string().nullable().optional(),
    linked_account_name: z.string().nullable().optional(),
    dismissed_as_duplicate: z.boolean().default(false),
    suggested_account_id: z.string().nullable().optional(),
    suggested_account_name: z.string().nullable().optional(),
    match_confidence: z.number().nullable().optional(),
  })
  .passthrough();
export type CreditReportAccount = z.infer<typeof CreditReportAccountSchema>;

export const CreditSummaryResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    composite_score: z.number().int().nullable().optional(),
    latest_scores: z.record(z.string(), CreditScoreRecordSchema.nullable()).optional(),
    scores: z.array(CreditScoreRecordSchema).default([]),
    score_history: z.array(CreditScoreRecordSchema).default([]),
    accounts: z.array(CreditReportAccountSchema).default([]),
    tradelines: z.array(CreditReportAccountSchema).default([]),
    unlinked_count: z.number().int().default(0),
  })
  .passthrough();
export type CreditSummaryResponse = z.infer<typeof CreditSummaryResponseSchema>;

export const ChecklistMemberSummarySchema = z
  .object({
    user_id: z.string(),
    display_name: z.string(),
    avatar_data_url: z.string().nullable().optional(),
    avatar_color: z.string().nullable().optional(),
    completed_count: z.number().int().default(0),
    total_count: z.number().int().default(0),
    pending_count: z.number().int().default(0),
    completion_bps: z.number().int().default(0),
  })
  .passthrough();
export type ChecklistMemberSummary = z.infer<typeof ChecklistMemberSummarySchema>;

export const ChecklistItemSchema = z
  .object({
    task_key: z.string(),
    id: z.string().optional(),
    member_id: z.string().nullable().optional(),
    owner_user_id: z.string().nullable().optional(),
    owner_name: z.string().nullable().optional(),
    owner_display_name: z.string().nullable().optional(),
    title: z.string(),
    description: z.string().default(''),
    category: z.string().default('general'),
    task_type: z.enum(['verify', 'input', 'decision']).or(z.string()).default('verify'),
    status: z.enum(['pending', 'completed', 'snoozed', 'dismissed']).or(z.string()).default('pending'),
    decision_value: z.string().nullable().optional(),
    user_note: z.string().nullable().optional(),
    due_date: z.string().nullable().optional(),
    action_route: z.string().nullable().optional(),
    is_custom: z.boolean().default(false),
  })
  .passthrough();
export type ChecklistItem = z.infer<typeof ChecklistItemSchema>;

export const ChecklistResponseSchema = z
  .object({
    member_id: z.string().nullable().optional(),
    completed_count: z.number().int().default(0),
    total_count: z.number().int().default(0),
    pending_count: z.number().int().optional(),
    completion_bps: z.number().int().default(0),
    members: z.array(ChecklistMemberSummarySchema).default([]),
    items: z.array(ChecklistItemSchema).default([]),
    tasks: z.array(ChecklistItemSchema).optional(),
  })
  .passthrough();
export type ChecklistResponse = z.infer<typeof ChecklistResponseSchema>;

// --- v2.24.0 First-Principles Finance System Audit ---

export const FinanceAuditCheckSchema = z
  .object({
    id: z.string(),
    pillar: z.enum(['net_worth', 'portfolio', 'cashflow', 'goals']).or(z.string()),
    title: z.string(),
    status: z.enum(['pass', 'warn', 'fail']).or(z.string()),
    detail: z.string().default(''),
    expected_minor: z.number().int().nullable().optional(),
    actual_minor: z.number().int().nullable().optional(),
    remediation: z.string().nullable().optional(),
  })
  .passthrough();
export type FinanceAuditCheck = z.infer<typeof FinanceAuditCheckSchema>;

export const FinanceAuditResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    month: z.string().optional(),
    overall_status: z.enum(['pass', 'warn', 'fail']).or(z.string()),
    score_pct: z.number(),
    passed_count: z.number().int().default(0),
    warn_count: z.number().int().default(0),
    fail_count: z.number().int().default(0),
    checks: z.array(FinanceAuditCheckSchema).default([]),
    run_at: z.string().optional(),
  })
  .passthrough();
export type FinanceAuditResponse = z.infer<typeof FinanceAuditResponseSchema>;

// --- v2.29.0 Autonomous Daemon & Privacy Egress Monitor ---

export const EgressLogEntrySchema = z
  .object({
    timestamp: z.string(),
    host: z.string(),
    provider: z.string().default('external'),
    method: z.string().default('GET'),
    status_code: z.number().int().nullable().optional(),
    allowed: z.boolean(),
    blocked_reason: z.string().nullable().optional(),
    bytes_received: z.number().int().default(0),
  })
  .passthrough();
export type EgressLogEntry = z.infer<typeof EgressLogEntrySchema>;

export const PrivacyEgressResponseSchema = z
  .object({
    strict_offline_mode: z.boolean().default(false),
    allowlist: z.array(z.string()).default([]),
    recent_requests: z.array(EgressLogEntrySchema).optional(),
    entries: z.array(EgressLogEntrySchema).optional(),
    events: z.array(EgressLogEntrySchema).optional(),
    requests: z.array(EgressLogEntrySchema).optional(),
    total_recorded: z.number().int().optional(),
    blocked_count: z.number().int().optional(),
  })
  .passthrough();
export type PrivacyEgressResponse = z.infer<typeof PrivacyEgressResponseSchema>;

export const SchedulerStatusResponseSchema = z
  .object({
    state: z.enum(['active', 'paused_locked', 'disabled']).or(z.string()).optional(),
    status: z.string().optional(),
    active: z.boolean().optional(),
    market_hours_active: z.boolean().optional(),
    quote_interval_seconds: z.number().int().optional(),
    plaid_interval_minutes: z.number().int().optional(),
    last_quote_sync_at: z.string().nullable().optional(),
    last_quote_sync: z.string().nullable().optional(),
    last_plaid_sync_at: z.string().nullable().optional(),
    last_plaid_sync: z.string().nullable().optional(),
    watched_inbox_path: z.string().nullable().optional(),
    inbox_watch_dir: z.string().nullable().optional(),
    watchdog_active: z.boolean().optional(),
    last_inbox_event_at: z.string().nullable().optional(),
  })
  .passthrough();
export type SchedulerStatusResponse = z.infer<typeof SchedulerStatusResponseSchema>;

// --- v2.31.0 Quantitative Portfolio Analytics & Monte Carlo Simulation ---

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

export const MonteCarloBandSchema = z
  .object({
    year: z.number().int(),
    p10_minor: z.number().int(),
    p25_minor: z.number().int(),
    p50_minor: z.number().int(),
    p75_minor: z.number().int(),
    p90_minor: z.number().int(),
  })
  .passthrough();
export type MonteCarloBand = z.infer<typeof MonteCarloBandSchema>;

export const MonteCarloResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    years: z.number().int(),
    simulations: z.number().int(),
    starting_net_worth_minor: z.number().int(),
    target_net_worth_minor: z.number().int().default(0),
    probability_of_success_bps: z.number().int().default(0),
    final_p10_minor: z.number().int(),
    final_p50_minor: z.number().int(),
    final_p90_minor: z.number().int(),
    bands: z.array(MonteCarloBandSchema).default([]),
  })
  .passthrough();
export type MonteCarloResponse = z.infer<typeof MonteCarloResponseSchema>;

// --- v3.0.0 Encrypted Vault Backup & iCloud/Syncthing Sync Folder ---

export const VaultBackupEntrySchema = z
  .object({
    filename: z.string(),
    path: z.string(),
    created_at: z.string(),
    size_bytes: z.number().int().default(0),
    db_sha256: z.string().default(''),
    app_version: z.string().optional(),
    encrypted_verified: z.boolean().optional(),
  })
  .passthrough();
export type VaultBackupEntry = z.infer<typeof VaultBackupEntrySchema>;

export const VaultBackupsResponseSchema = z
  .object({
    backup_dir: z.string().default(''),
    backups: z.array(VaultBackupEntrySchema).default([]),
  })
  .passthrough();
export type VaultBackupsResponse = z.infer<typeof VaultBackupsResponseSchema>;

export const VaultBackupVerifyResponseSchema = z
  .object({
    valid: z.boolean(),
    path: z.string().optional(),
    filename: z.string().optional(),
    db_sha256: z.string().default(''),
    encrypted_db: z.boolean().optional(),
    app_version: z.string().optional(),
    created_at: z.string().optional(),
    error: z.string().nullable().optional(),
  })
  .passthrough();
export type VaultBackupVerifyResponse = z.infer<typeof VaultBackupVerifyResponseSchema>;

export const VaultBackupCreateResponseSchema = z
  .object({
    backup: VaultBackupEntrySchema.optional(),
    backup_dir: z.string().optional(),
    backups: z.array(VaultBackupEntrySchema).optional(),
  })
  .passthrough();
export type VaultBackupCreateResponse = z.infer<typeof VaultBackupCreateResponseSchema>;
