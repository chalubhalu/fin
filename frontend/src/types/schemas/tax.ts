import { z } from 'zod';
import { IncomeReconciliationSchema } from './planning';

export const TaxFilingStatusCatalogItemSchema = z.object({
  code: z.string(),
  label: z.string(),
  short_label: z.string(),
});
export type TaxFilingStatusCatalogItem = z.infer<typeof TaxFilingStatusCatalogItemSchema>;

export const TaxStateCatalogItemSchema = z.object({
  code: z.string(),
  name: z.string(),
  agency: z.string(),
  tax_type: z.string(),
  hsa_conforms: z.boolean(),
  has_sdi_vpdi: z.boolean(),
});
export type TaxStateCatalogItem = z.infer<typeof TaxStateCatalogItemSchema>;

export const TaxJurisdictionsResponseSchema = z.object({
  filing_statuses: z.array(TaxFilingStatusCatalogItemSchema),
  states: z.array(TaxStateCatalogItemSchema),
});
export type TaxJurisdictionsResponse = z.infer<typeof TaxJurisdictionsResponseSchema>;

export const TaxProfileSchema = z.object({
  tax_year: z.number().int(),
  filing_status: z.string(),
  filing_status_label: z.string().optional(),
  state: z.string(),
  state_name: z.string().optional(),
  state_agency: z.string().optional(),
  dependents_count: z.number().int(),
  other_income_minor: z.number().int(),
  itemized_deductions_minor: z.number().int(),
  prior_year_fed_tax_minor: z.number().int(),
  prior_year_ca_tax_minor: z.number().int(),
  prior_year_state_tax_minor: z.number().int().optional(),
  quarterly_payments_made_minor: z.number().int(),
  qualified_dividends_minor: z.number().int().default(0).optional(),
  long_term_cap_gains_minor: z.number().int().default(0).optional(),
  short_term_cap_gains_minor: z.number().int().default(0).optional(),
  interest_income_minor: z.number().int().default(0).optional(),
  capital_loss_carryover_minor: z.number().int().default(0).optional(),
  mortgage_interest_minor: z.number().int().default(0).optional(),
  property_tax_minor: z.number().int().default(0).optional(),
  charitable_contributions_minor: z.number().int().default(0).optional(),
});
export type TaxProfile = z.infer<typeof TaxProfileSchema>;

export const PaystubBreakdownSchema = z.object({
  earnings_items: z
    .array(
      z.object({
        label: z.string(),
        hours_decimal: z.string().nullable().optional(),
        amount_minor: z.number().int(),
        category: z.string().optional(),
      }),
    )
    .default([]),
  deduction_items: z
    .array(
      z.object({
        label: z.string(),
        employee_minor: z.number().int(),
        employer_minor: z.number().int().default(0),
        category: z.string().optional(),
      }),
    )
    .default([]),
  tax_items: z
    .array(
      z.object({
        label: z.string(),
        amount_minor: z.number().int(),
        category: z.string().optional(),
      }),
    )
    .default([]),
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

export const PaystubIngestResponseSchema = z.object({
  paystub: PaystubSnapshotDTOSchema,
  extracted_fields: z.array(z.string()),
  matched_lines: z.array(PaystubMatchedLineSchema).optional(),
  raw_line_count: z.number().int().optional(),
  warnings: z.array(z.string()),
});

export const QuarterlyTaxPaymentSchema = z.object({
  quarter: z.string(),
  due_date: z.string(),
  recommended_payment_minor: z.number().int(),
  fed_recommended_minor: z.number().int().optional(),
  state_recommended_minor: z.number().int().optional(),
});

export const TaxJurisdictionSummarySchema = z.object({
  label: z.string(),
  state_code: z.string().optional(),
  agency: z.string().optional(),
  tax_type: z.string().optional(),
  period_label: z.string(),
  taxable_income_minor: z.number().int(),
  estimated_tax_minor: z.number().int(),
  taxes_paid_minor: z.number().int(),
  effective_rate_bps: z.number().int(),
  balance_due_minor: z.number().int(),
  next_due_date: z.string(),
});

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
    key_metrics: z.record(z.string(), z.union([z.number(), z.string(), z.null()])).default({}),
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
    validation_warnings: z
      .array(
        z
          .object({
            code: z.string(),
            message: z.string(),
            severity: z.string().optional(),
          })
          .passthrough(),
      )
      .optional(),
  })
  .passthrough();
export type TaxFiledReturn = z.infer<typeof TaxFiledReturnSchema>;

export const TaxIncomeBreakdownIncludedSchema = z.object({
  id: z.string(),
  partner_user_id: z.string(),
  partner_name: z.string(),
  employer_name: z.string().nullable(),
  pay_date: z.string(),
  tax_year: z.number().int(),
  source_type: z.string(),
  is_full_year_summary: z.boolean(),
  pay_periods_per_year: z.number().int(),
  periods_elapsed: z.number().int(),
  annualization_mode: z.enum(['as_is', 'annualized']),
  ytd_gross_minor: z.number().int(),
  counted_gross_minor: z.number().int(),
  counted_pretax_minor: z.number().int(),
  counted_fed_withheld_minor: z.number().int(),
  counted_state_withheld_minor: z.number().int(),
});
export type TaxIncomeBreakdownIncluded = z.infer<typeof TaxIncomeBreakdownIncludedSchema>;

export const TaxIncomeBreakdownSupersededSchema = z.object({
  id: z.string(),
  partner_user_id: z.string(),
  partner_name: z.string(),
  employer_name: z.string().nullable(),
  pay_date: z.string(),
  tax_year: z.number().int(),
  ytd_gross_minor: z.number().int(),
  reason: z.string(),
  superseded_by_id: z.string(),
});
export type TaxIncomeBreakdownSuperseded = z.infer<typeof TaxIncomeBreakdownSupersededSchema>;

export const TaxIncomeBreakdownSchema = z.object({
  included_paystubs: z.array(TaxIncomeBreakdownIncludedSchema),
  superseded_paystubs: z.array(TaxIncomeBreakdownSupersededSchema),
  other_income_minor: z.number().int(),
  w2_gross_total_minor: z.number().int(),
  total_gross_minor: z.number().int(),
  pretax_fed_minor: z.number().int(),
  pretax_state_minor: z.number().int(),
  fed_deduction_minor: z.number().int(),
  fed_deduction_type: z.enum(['standard', 'itemized']),
  selection_rule: z.string(),
});
export type TaxIncomeBreakdown = z.infer<typeof TaxIncomeBreakdownSchema>;

export const TaxMarginalRatesSchema = z
  .object({
    fed_ordinary_marginal_bps: z.number().int(),
    fed_ltcg_marginal_bps: z.number().int(),
    state_marginal_bps: z.number().int(),
    niit_marginal_bps: z.number().int().default(0),
    addl_medicare_marginal_bps: z.number().int().default(0),
    combined_ordinary_marginal_bps: z.number().int(),
    combined_ltcg_marginal_bps: z.number().int(),
    fed_bracket_headroom_minor: z.number().int().nullable(),
    state_bracket_headroom_minor: z.number().int().nullable(),
    fed_bracket_ladder: z
      .array(
        z.object({
          rate_bps: z.number().int(),
          floor_minor: z.number().int(),
          ceiling_minor: z.number().int().nullable(),
          filled_minor: z.number().int(),
          width_minor: z.number().int().nullable(),
          is_current: z.boolean(),
        }),
      )
      .default([]),
    state_bracket_ladder: z
      .array(
        z.object({
          rate_bps: z.number().int(),
          floor_minor: z.number().int(),
          ceiling_minor: z.number().int().nullable(),
          filled_minor: z.number().int(),
          width_minor: z.number().int().nullable(),
          is_current: z.boolean(),
        }),
      )
      .default([]),
  })
  .passthrough();

export const TaxCliffItemSchema = z
  .object({
    id: z.string(),
    label: z.string(),
    status: z.enum(['below', 'approaching', 'triggered']).or(z.string()),
    priority: z.enum(['critical', 'reference']).optional(),
    is_new_this_year: z.boolean().optional(),
    current_minor: z.number().int(),
    threshold_minor: z.number().int(),
    headroom_minor: z.number().int(),
    detail: z.string(),
    estimated_shortfall_minor: z.number().int().optional(),
    w4_extra_per_paycheck_minor: z.number().int().optional(),
  })
  .passthrough();

export const TaxDeductionSummarySchema = z
  .object({
    fed_standard_minor: z.number().int(),
    fed_itemized_minor: z.number().int(),
    fed_chosen_type: z.string(),
    fed_deduction_minor: z.number().int().optional(),
    salt_cap_minor: z.number().int(),
    fed_salt_deductible_minor: z.number().int().optional(),
    salt_capped_loss_minor: z.number().int(),
    state_standard_minor: z.number().int().optional(),
    state_itemized_minor: z.number().int().optional(),
    state_chosen_type: z.string().optional(),
    itemizing_advantage_minor: z.number().int().optional(),
  })
  .passthrough();

export const TaxSafeHarborSchema = z
  .object({
    target_minor: z.number().int(),
    paid_minor: z.number().int(),
    gap_minor: z.number().int(),
    rule_used: z.string().optional(),
    prior_year_tax_minor: z.number().int().optional(),
    prior_year_source: z.string().nullable().optional(),
    ca_high_income_disallowed: z.boolean().optional(),
  })
  .passthrough();

export const TaxEstimateResponseSchema = z.object({
  status: z.enum(['ok', 'ready', 'needs_setup']).optional(),
  missing: z.array(z.string()).optional(),
  tax_year: z.number().int(),
  available_tax_years: z.array(z.number().int()).optional(),
  tax_regime: z.string().optional(),
  filing_status: z.string(),
  filing_status_label: z.string().optional(),
  filing_status_short: z.string().optional(),
  state_code: z.string().optional(),
  state_name: z.string().optional(),
  state_agency: z.string().optional(),
  state_tax_type: z.string().optional(),
  hsa_state_nonconforming: z.boolean().optional(),
  state: z.union([z.string(), TaxJurisdictionSummarySchema]),
  annualized_gross_minor: z.number().int(),
  pretax_deductions_minor: z.number().int(),
  agi_minor: z.number().int(),
  fed_taxable_income_minor: z.number().int(),
  state_taxable_income_minor: z.number().int().optional(),
  ca_taxable_income_minor: z.number().int(),
  fed_liability_minor: z.number().int(),
  state_liability_minor: z.number().int().optional(),
  ca_liability_minor: z.number().int(),
  total_liability_minor: z.number().int(),
  projected_fed_withheld_minor: z.number().int(),
  projected_state_withheld_minor: z.number().int().optional(),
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
  filed_return: TaxFiledReturnSchema.nullable().optional(),
  income_reconciliation: IncomeReconciliationSchema.nullable().optional(),
  income_breakdown: TaxIncomeBreakdownSchema.nullable().optional(),
  marginal_rates: TaxMarginalRatesSchema.nullable().optional(),
  cliff_radar: z.array(TaxCliffItemSchema).optional(),
  form_trace: z
    .object({
      federal_form: z.string(),
      federal_lines: z.array(
        z.object({
          line: z.string(),
          label: z.string(),
          amount_minor: z.number().int(),
          source: z.string(),
          note: z.string().nullable().optional(),
        }),
      ),
      state_form: z.string(),
      state_lines: z.array(
        z.object({
          line: z.string(),
          label: z.string(),
          amount_minor: z.number().int(),
          source: z.string(),
          note: z.string().nullable().optional(),
        }),
      ),
    })
    .passthrough()
    .nullable()
    .optional(),
  deduction_summary: TaxDeductionSummarySchema.nullable().optional(),
  federal_safe_harbor: TaxSafeHarborSchema.nullable().optional(),
  state_safe_harbor: TaxSafeHarborSchema.nullable().optional(),
  yoy_comparison: z
    .object({
      prior_year: z.number().int(),
      prior_fed_agi_minor: z.number().int().nullable().optional(),
      current_fed_agi_minor: z.number().int(),
      agi_delta_minor: z.number().int().nullable().optional(),
      prior_total_tax_minor: z.number().int().nullable().optional(),
      current_total_tax_minor: z.number().int(),
      total_tax_delta_minor: z.number().int().nullable().optional(),
    })
    .passthrough()
    .nullable()
    .optional(),
  document_carryover_checklist: z
    .array(
      z.object({
        form_type: z.string(),
        issuer: z.string().nullable().optional(),
        prior_citation: z.string().nullable().optional(),
        status: z.enum(['matched', 'missing']).or(z.string()),
        current_doc_title: z.string().nullable().optional(),
      }),
    )
    .optional(),
  diagnostics: z
    .array(
      z
        .object({
          id: z.string(),
          severity: z.enum(['high', 'medium', 'info']).or(z.string()),
          title: z.string(),
          detail: z.string(),
          impact_minor: z.number().int().nullable().optional(),
          action_label: z.string().nullable().optional(),
          action_kind: z.enum(['what_if', 'advisor', 'setup']).or(z.string()).nullable().optional(),
          advisor_prompt: z.string().nullable().optional(),
          what_if_preset: z.record(z.string(), z.number()).nullable().optional(),
        })
        .passthrough(),
    )
    .optional(),
  pretax_401k_minor: z.number().int().optional(),
  pretax_hsa_minor: z.number().int().optional(),
  hsa_er_seed_minor: z.number().int().optional(),
  tax_advantaged_utilization: z
    .object({
      tax_year: z.number().int().optional(),
      per_partner: z
        .array(
          z
            .object({
              partner_user_id: z.string().optional(),
              partner_name: z.string().optional(),
              ee_401k_minor: z.number().int().optional(),
              ee_401k_limit_minor: z.number().int().optional(),
              ee_401k_remaining_minor: z.number().int().optional(),
              ee_401k_maxed: z.boolean().optional(),
              er_401k_match_minor: z.number().int().optional(),
              aftertax_401k_minor: z.number().int().optional(),
              total_415c_minor: z.number().int().optional(),
              limit_415c_minor: z.number().int().optional(),
              remaining_415c_minor: z.number().int().optional(),
              maxed_415c: z.boolean().optional(),
              hsa_ee_minor: z.number().int().optional(),
              hsa_er_seed_minor: z.number().int().optional(),
              health_fsa_minor: z.number().int().optional(),
              pretax_401k_minor: z.number().int().optional(),
              limit_401k_minor: z.number().int().optional(),
              remaining_401k_minor: z.number().int().optional(),
              mega_backdoor_remaining_minor: z.number().int().optional(),
            })
            .passthrough(),
        )
        .default([]),
      household_hsa: z
        .object({
          total_hsa_minor: z.number().int().optional(),
          hsa_ee_minor: z.number().int().optional(),
          hsa_er_seed_minor: z.number().int().optional(),
          hsa_limit_minor: z.number().int().optional(),
          hsa_remaining_minor: z.number().int().optional(),
          hsa_maxed: z.boolean().optional(),
        })
        .passthrough()
        .optional(),
      health_fsa_minor: z.number().int().optional(),
    })
    .passthrough()
    .nullable()
    .optional(),
  fed_regular_tax_minor: z.number().int().optional(),
  fed_ltcg_tax_minor: z.number().int().optional(),
  niit_minor: z.number().int().optional(),
  schedule_2_total_minor: z.number().int().optional(),
  additional_medicare_withheld_credit_minor: z.number().int().optional(),
  prior_year_source: z.string().nullable().optional(),
  data_source: z.string().optional(),
});
export type TaxEstimateResponse = z.infer<typeof TaxEstimateResponseSchema>;

export interface TaxScenarioRequest {
  tax_year: number;
  scope?: string;
  delta_ordinary_income_minor?: number;
  delta_ltcg_minor?: number;
  delta_qualified_dividends_minor?: number;
  delta_pretax_401k_minor?: number;
  delta_pretax_hsa_minor?: number;
  delta_charitable_minor?: number;
  delta_roth_conversion_minor?: number;
  delta_withholding_minor?: number;
}

export const TaxScenarioSummarySchema = z
  .object({
    agi_minor: z.number().int(),
    fed_liability_minor: z.number().int(),
    state_liability_minor: z.number().int(),
    niit_minor: z.number().int().default(0),
    total_liability_minor: z.number().int(),
    net_balance_due_minor: z.number().int(),
    effective_rate_bps: z.number().int(),
    combined_ordinary_marginal_bps: z.number().int(),
    deduction_summary: TaxDeductionSummarySchema.nullable().optional(),
    marginal_rates: TaxMarginalRatesSchema.nullable().optional(),
  })
  .passthrough();

export const TaxScenarioResponseSchema = z
  .object({
    baseline: TaxScenarioSummarySchema,
    scenario: TaxScenarioSummarySchema,
    deltas: z
      .object({
        fed_tax_delta_minor: z.number().int(),
        state_tax_delta_minor: z.number().int(),
        niit_delta_minor: z.number().int(),
        total_tax_delta_minor: z.number().int(),
        net_balance_delta_minor: z.number().int(),
        effective_rate_delta_bps: z.number().int(),
        marginal_rate_delta_bps: z.number().int(),
        effective_marginal_rate_on_delta_bps: z.number().int(),
      })
      .passthrough(),
    newly_triggered_cliffs: z.array(TaxCliffItemSchema).default([]),
  })
  .passthrough();
export type TaxScenarioResponse = z.infer<typeof TaxScenarioResponseSchema>;
