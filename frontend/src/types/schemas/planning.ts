import { z } from 'zod';
import { ViewScopeSchema } from './common';
import { DocumentCitationDTOSchema } from './documents';

export const AccountAssumptionSchema = z.object({
  account_id: z.string(),
  account_name: z.string(),
  account_class: z.string(),
  expected_annual_return_bps: z.number().int(),
  monthly_contribution_minor: z.number().int(),
});

export const Historical10yBucketSchema = z.object({
  asset_class: z.string(),
  label: z.string(),
  proxy_ticker: z.string(),
  value_minor: z.number().int(),
  weight_bps: z.number().int(),
  return_10y_bps: z.number().int(),
  contribution_bps: z.number().int(),
});
export type Historical10yBucket = z.infer<typeof Historical10yBucketSchema>;

export const Historical10yHoldingSchema = z
  .object({
    symbol: z.string(),
    name: z.string(),
    asset_class: z.string(),
    value_minor: z.number().int(),
    weight_bps: z.number().int(),
    return_10y_bps: z.number().int(),
    raw_return_10y_bps: z.number().int().optional(),
    dividend_yield_bps: z.number().int().optional(),
    contribution_bps: z.number().int(),
    source: z.string(),
    proxy_ticker: z.string().nullable().optional(),
    capped: z.boolean().optional(),
  })
  .passthrough();
export type Historical10yHolding = z.infer<typeof Historical10yHoldingSchema>;

export const Historical10yModelSchema = z.object({
  basis: z.string(),
  period_label: z.string(),
  source_citation: z.string(),
  weighted_return_10y_bps: z.number().int(),
  weighted_price_return_bps: z.number().int().optional(),
  weighted_dividend_yield_bps: z.number().int().optional(),
  historical_cagr_bps: z.number().int().nullable().optional(),
  benchmark_return_10y_bps: z.number().int().optional(),
  spy_10y_return_bps: z.number().int().optional(),
  spy_dividend_yield_bps: z.number().int().optional(),
  total_assets_minor: z.number().int(),
  buckets: z.array(Historical10yBucketSchema).default([]),
  holdings_breakdown: z.array(Historical10yHoldingSchema).optional(),
});
export type Historical10yModel = z.infer<typeof Historical10yModelSchema>;

export const IncomeReconciliationSchema = z.object({
  status: z.string(),
  cashflow_stream_count: z.number().int(),
  cashflow_annual_gross_minor: z.number().int(),
  tax_source_count: z.number().int(),
  tax_annual_gross_minor: z.number().int(),
  gap_minor: z.number().int(),
  summary: z.string(),
  action_label: z.string().nullable().optional(),
  action_route: z.string().nullable().optional(),
});
export type IncomeReconciliation = z.infer<typeof IncomeReconciliationSchema>;

export const ProjectionAssumptionsResponseSchema = z.object({
  use_cashflow_savings: z.boolean().default(true),
  cashflow_scenario: z.enum(['low', 'typical', 'high']).default('typical'),
  use_unified_return: z.boolean().default(true),
  unified_return_bps: z.number().int().default(700),
  inflation_bps: z.number().int(),
  horizon_years: z.number().int(),
  account_assumptions: z.array(AccountAssumptionSchema),
  historical_10y_model: Historical10yModelSchema.nullable().optional(),
  effective_unified_return_bps: z.number().int().optional(),
  using_10y_mix_default: z.boolean().optional(),
  reinvest_dividends: z.boolean().optional(),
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
  w2_income_active: z.boolean().optional(),
  w2_income_factor_bps: z.number().int().optional(),
  annual_contribution_minor: z.number().int().optional(),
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
  effective_compounding_return_bps: z.number().int().optional(),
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
  modeling_effect: z.string().nullable().optional(),
});
export type EnrichedMilestoneSummary = z.infer<typeof EnrichedMilestoneSummarySchema>;

export const MilestoneEffectSchema = z.object({
  milestone_id: z.string(),
  title: z.string(),
  category: z.string(),
  target_year: z.number().int(),
  effect: z.string(),
  linked_person_name: z.string().nullable().optional(),
});
export type MilestoneEffect = z.infer<typeof MilestoneEffectSchema>;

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
  milestone_effects: z.array(MilestoneEffectSchema).optional(),
  historical_10y_model: Historical10yModelSchema.nullable().optional(),
  effective_unified_return_bps: z.number().int().optional(),
  using_10y_mix_default: z.boolean().optional(),
  reinvest_dividends: z.boolean().optional(),
  projected_reinvested_dividends_minor: z.number().int().optional(),
  annual_dividend_income_minor: z.number().int().optional(),
  benchmark_mode: z.enum(['portfolio', 'spy']).optional(),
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

export const MonteCarloP90StrategySchema = z
  .object({
    id: z.string(),
    title: z.string(),
    category: z.enum(['compounding', 'tax_efficiency', 'allocation', 'savings_rate', 'risk']).or(z.string()),
    impact_label: z.string(),
    rationale: z.string(),
    advisor_prompt: z.string(),
  })
  .passthrough();
export type MonteCarloP90Strategy = z.infer<typeof MonteCarloP90StrategySchema>;

export const MonteCarloResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    years: z.number().int(),
    simulations: z.number().int(),
    starting_net_worth_minor: z.number().int(),
    target_net_worth_minor: z.number().int().optional(),
    probability_of_success_bps: z.number().int().optional(),
    final_p10_minor: z.number().int(),
    final_p50_minor: z.number().int(),
    final_p90_minor: z.number().int(),
    p90_spread_minor: z.number().int().optional(),
    p90_strategies: z.array(MonteCarloP90StrategySchema).optional(),
    bands: z.array(MonteCarloBandSchema).default([]),
    target_label: z.string().optional(),
    target_year: z.number().int().optional(),
    success_criterion: z.string().optional(),
    basis: z.enum(['real', 'nominal']).optional(),
    effective_return_bps: z.number().int().optional(),
    inflation_bps: z.number().int().optional(),
    volatility_bps: z.number().int().optional(),
    reinvest_dividends: z.boolean().optional(),
    benchmark_mode: z.enum(['portfolio', 'spy']).optional(),
  })
  .passthrough();
export type MonteCarloResponse = z.infer<typeof MonteCarloResponseSchema>;

// --- v3.6.0 Advisor Chat Threads, Starter Prompts & Local Gemma 4 ---

export const AdvisorContextPresetSchema = z.enum([
  'all',
  'portfolio',
  'tax',
  'cashflow',
  'retirement',
  'documents',
]);
export type AdvisorContextPreset = z.infer<typeof AdvisorContextPresetSchema>;

export const AdvisorPromptSchema = z.object({
  id: z.string(),
  title: z.string(),
  prompt: z.string(),
  context_preset: AdvisorContextPresetSchema.or(z.string()),
  category: z.string(),
});
export type AdvisorPrompt = z.infer<typeof AdvisorPromptSchema>;

export const AdvisorPromptsResponseSchema = z.object({
  scope: ViewScopeSchema,
  prompts: z.array(AdvisorPromptSchema),
});
export type AdvisorPromptsResponse = z.infer<typeof AdvisorPromptsResponseSchema>;

export const AdvisorThreadSchema = z.object({
  id: z.string(),
  title: z.string(),
  scope: ViewScopeSchema,
  context_preset: AdvisorContextPresetSchema.or(z.string()),
  message_count: z.number().int(),
  last_message_preview: z.string().nullable().optional(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type AdvisorThread = z.infer<typeof AdvisorThreadSchema>;

export const AdvisorThreadsResponseSchema = z.object({
  threads: z.array(AdvisorThreadSchema),
});
export type AdvisorThreadsResponse = z.infer<typeof AdvisorThreadsResponseSchema>;

export const AdvisorKeyMetricSchema = z.object({
  label: z.string(),
  value: z.string(),
  tone: z.enum(['neutral', 'positive', 'warning']).default('neutral'),
});
export type AdvisorKeyMetric = z.infer<typeof AdvisorKeyMetricSchema>;

export const AdvisorSuggestedActionSchema = z.object({
  id: z.string(),
  label: z.string(),
  kind: z.enum(['navigate', 'create_task', 'prompt']),
  route: z.string().nullable().optional(),
  task_title: z.string().nullable().optional(),
  task_category: z.string().nullable().optional(),
  prompt: z.string().nullable().optional(),
});
export type AdvisorSuggestedAction = z.infer<typeof AdvisorSuggestedActionSchema>;

export const AdvisorGroundingStepSchema = z.object({
  label: z.string(),
  detail: z.string(),
});
export type AdvisorGroundingStep = z.infer<typeof AdvisorGroundingStepSchema>;

export const AdvisorCitationSchema = z.object({
  index: z.number().int().nullable().optional(),
  source_kind: z.enum(['document', 'ledger']).nullable().optional(),
  document_id: z.string().nullable().optional(),
  title: z.string(),
  section_label: z.string(),
  snippet: z.string(),
  route: z.string().nullable().optional(),
  citation_label: z.string().nullable().optional(),
  score: z.number().optional(),
  category: z.string().optional(),
  document_date: z.string().optional(),
  version_number: z.number().int().optional(),
  page_start: z.number().int().nullable().optional(),
  is_user_note: z.boolean().optional(),
});
export type AdvisorCitation = z.infer<typeof AdvisorCitationSchema>;

export const AdvisorMessageSchema = z.object({
  id: z.string(),
  thread_id: z.string(),
  role: z.enum(['user', 'assistant']),
  content: z.string(),
  model_used: z.string().nullable().optional(),
  provider_used: z.string().nullable().optional(),
  context_tags: z.array(z.string()).default([]),
  citations: z.array(AdvisorCitationSchema).default([]),
  key_metrics: z.array(AdvisorKeyMetricSchema).default([]),
  suggested_actions: z.array(AdvisorSuggestedActionSchema).default([]),
  follow_ups: z.array(z.string()).default([]),
  grounding_steps: z.array(AdvisorGroundingStepSchema).default([]),
  created_at: z.string(),
});
export type AdvisorMessage = z.infer<typeof AdvisorMessageSchema>;

export const AdvisorThreadDetailResponseSchema = z.object({
  thread: AdvisorThreadSchema,
  messages: z.array(AdvisorMessageSchema),
});
export type AdvisorThreadDetailResponse = z.infer<typeof AdvisorThreadDetailResponseSchema>;

export const AdvisorSendMessageResponseSchema = z.object({
  thread: AdvisorThreadSchema,
  user_message: AdvisorMessageSchema,
  assistant_message: AdvisorMessageSchema,
});
export type AdvisorSendMessageResponse = z.infer<typeof AdvisorSendMessageResponseSchema>;

export const AdvisorRegenerateResponseSchema = z.object({
  thread: AdvisorThreadSchema,
  assistant_message: AdvisorMessageSchema,
});
export type AdvisorRegenerateResponse = z.infer<typeof AdvisorRegenerateResponseSchema>;
