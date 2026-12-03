export interface FilingStatusOption {
  code: string;
  label: string;
  short_label: string;
}

export interface TaxStateOption {
  code: string;
  name: string;
  agency: string;
  tax_type: string;
  hsa_conforms: boolean;
  has_sdi_vpdi: boolean;
}

export const DEFAULT_FILING_STATUSES: FilingStatusOption[] = [
  { code: 'single', label: 'Single', short_label: 'Single' },
  { code: 'mfj', label: 'Married Filing Jointly', short_label: 'MFJ' },
  { code: 'mfs', label: 'Married Filing Separately', short_label: 'MFS' },
  { code: 'hoh', label: 'Head of Household', short_label: 'HOH' },
  { code: 'non_us', label: 'Non-US / Exempt', short_label: 'Non-US' },
];

export const DEFAULT_US_STATES: TaxStateOption[] = [
  { code: 'AL', name: 'Alabama', agency: 'AL DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'AK', name: 'Alaska', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'AZ', name: 'Arizona', agency: 'AZ DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'AR', name: 'Arkansas', agency: 'AR DFA', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'CA', name: 'California', agency: 'CA FTB', tax_type: 'progressive', hsa_conforms: false, has_sdi_vpdi: true },
  { code: 'CO', name: 'Colorado', agency: 'CO DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'CT', name: 'Connecticut', agency: 'CT DRS', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'DE', name: 'Delaware', agency: 'DE DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'DC', name: 'District of Columbia', agency: 'DC OTR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'FL', name: 'Florida', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'GA', name: 'Georgia', agency: 'GA DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'HI', name: 'Hawaii', agency: 'HI DOTAX', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: true },
  { code: 'ID', name: 'Idaho', agency: 'ID STC', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'IL', name: 'Illinois', agency: 'IL DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'IN', name: 'Indiana', agency: 'IN DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'IA', name: 'Iowa', agency: 'IA DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'KS', name: 'Kansas', agency: 'KS DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'KY', name: 'Kentucky', agency: 'KY DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'LA', name: 'Louisiana', agency: 'LA LDR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'ME', name: 'Maine', agency: 'ME MRS', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MD', name: 'Maryland', agency: 'MD Comptroller', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MA', name: 'Massachusetts', agency: 'MA DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MI', name: 'Michigan', agency: 'MI Treasury', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MN', name: 'Minnesota', agency: 'MN DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MS', name: 'Mississippi', agency: 'MS DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MO', name: 'Missouri', agency: 'MO DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'MT', name: 'Montana', agency: 'MT DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NE', name: 'Nebraska', agency: 'NE DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NV', name: 'Nevada', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NH', name: 'New Hampshire', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NJ', name: 'New Jersey', agency: 'NJ Taxation', tax_type: 'progressive', hsa_conforms: false, has_sdi_vpdi: true },
  { code: 'NM', name: 'New Mexico', agency: 'NM TRD', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NY', name: 'New York', agency: 'NY DTF', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: true },
  { code: 'NC', name: 'North Carolina', agency: 'NC DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'ND', name: 'North Dakota', agency: 'ND Tax', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'OH', name: 'Ohio', agency: 'OH Tax', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'OK', name: 'Oklahoma', agency: 'OK OTC', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'OR', name: 'Oregon', agency: 'OR DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'PA', name: 'Pennsylvania', agency: 'PA DOR', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'RI', name: 'Rhode Island', agency: 'RI Taxation', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: true },
  { code: 'SC', name: 'South Carolina', agency: 'SC DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'SD', name: 'South Dakota', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'TN', name: 'Tennessee', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'TX', name: 'Texas', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'UT', name: 'Utah', agency: 'UT STC', tax_type: 'flat', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'VT', name: 'Vermont', agency: 'VT Taxes', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'VA', name: 'Virginia', agency: 'VA Tax', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'WA', name: 'Washington', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'WV', name: 'West Virginia', agency: 'WV Tax', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'WI', name: 'Wisconsin', agency: 'WI DOR', tax_type: 'progressive', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'WY', name: 'Wyoming', agency: 'No State Income Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
  { code: 'NONE', name: 'No State / Non-US', agency: 'No State Tax', tax_type: 'none', hsa_conforms: true, has_sdi_vpdi: false },
];

export function findFilingStatusOption(
  code: string | undefined,
  options: FilingStatusOption[] = DEFAULT_FILING_STATUSES,
): FilingStatusOption {
  const clean = (code ?? 'mfj').toLowerCase();
  return options.find((o) => o.code === clean) ?? DEFAULT_FILING_STATUSES[1]!;
}

export function findTaxStateOption(
  code: string | undefined,
  options: TaxStateOption[] = DEFAULT_US_STATES,
): TaxStateOption {
  const clean = (code ?? 'CA').toUpperCase();
  return options.find((s) => s.code === clean) ?? DEFAULT_US_STATES.find((s) => s.code === 'CA')!;
}
