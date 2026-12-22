import { z } from 'zod';
import { ViewScopeSchema } from './common';
import { IncomeReconciliationSchema } from './planning';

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
  income_source: z.enum(['ytd_paystubs', 'transactions', 'plan']).optional(),
  period_months: z.number().int().optional(),
  data_coverage: z
    .object({
      earliest_valid_month: z.string().nullable().optional(),
      latest_valid_month: z.string().nullable().optional(),
      available_months_through_selected: z.number().int().nullable().optional(),
    })
    .optional(),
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
  source: z
    .enum(['post_tax_surplus', 'payroll_pretax', 'payroll_aftertax', 'employer_match', 'payroll_rsu'])
    .default('post_tax_surplus'),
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
  income_reconciliation: IncomeReconciliationSchema.nullable().optional(),
});
export type CashflowModelResponse = z.infer<typeof CashflowModelResponseSchema>;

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
  source: z
    .enum(['post_tax_surplus', 'payroll_pretax', 'payroll_aftertax', 'employer_match', 'payroll_rsu'])
    .default('post_tax_surplus'),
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
