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
});
export type TaxEstimateResponse = z.infer<typeof TaxEstimateResponseSchema>;
