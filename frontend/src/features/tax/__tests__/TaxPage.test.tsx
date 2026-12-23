import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TaxPage } from '../TaxPage';
import { FederalStateTaxCard } from '../../../components/widgets/FederalStateTaxCard';
import { useUiStore } from '../../../stores/ui-store';

describe('v2.27.0 TaxPage Filed Return & Sub-Documents Inspector', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useUiStore.setState({ privacyMode: false });
  });

  it('switches to 2025, renders filed_return actuals, clickable insights, and filterable sub-documents respecting privacyMode', async () => {
    useUiStore.setState({ privacyMode: false });

    const filedReturn2025 = {
      document_id: 'doc-tax-2025',
      document_title: '2025 Synthetic Joint Tax Packet.pdf',
      tax_year: 2025,
      page_count: 14,
      actuals: {
        fed_wages_minor: 28_000_000,
        fed_agi_minor: 31_500_000,
        fed_deduction_minor: 3_150_000,
        fed_taxable_income_minor: 28_350_000,
        fed_total_tax_minor: 5_420_000,
        fed_withheld_minor: 5_800_000,
        fed_refund_minor: 380_000,
        fed_owed_minor: 0,
        fed_effective_rate_bps: 1721,
        ca_agi_minor: 31_500_000,
        ca_total_tax_minor: 2_310_000,
        ca_withheld_minor: 2_150_000,
        ca_refund_minor: 0,
        ca_owed_minor: 160_000,
        ca_effective_rate_bps: 733,
        combined_effective_rate_bps: 2454,
        safe_harbor_fed_110_minor: 5_962_000,
        safe_harbor_ca_110_minor: 2_541_000,
      },
      sub_documents: [
        {
          sub_doc_id: 'sub-1040',
          form_type: 'Form 1040',
          category_group: 'federal_return',
          title: 'Form 1040 U.S. Individual Income Tax Return',
          issuer: 'IRS',
          page_start: 1,
          page_end: 2,
          page_count: 2,
          citation_label: 'Form 1040 · pp. 1–2',
          key_metrics: {
            fed_agi_minor: 31_500_000,
            fed_total_tax_minor: 5_420_000,
          },
          excerpt: 'Form 1040 Line 11 Adjusted Gross Income $315,000; Line 24 Total Tax $54,200.',
        },
        {
          sub_doc_id: 'sub-ca540',
          form_type: 'CA Form 540',
          category_group: 'state_return',
          title: 'California Resident Income Tax Return (Form 540)',
          issuer: 'CA FTB',
          page_start: 5,
          page_end: 7,
          page_count: 3,
          citation_label: 'CA Form 540 · pp. 5–7',
          key_metrics: {
            ca_total_tax_minor: 2_310_000,
          },
          excerpt: 'CA Form 540 Taxable Income and Total Tax $23,100.',
        },
        {
          sub_doc_id: 'sub-w2',
          form_type: 'Form W-2',
          category_group: 'income_forms',
          title: 'Form W-2 Wage and Tax Statement',
          issuer: 'Acme Synthetic Inc.',
          page_start: 9,
          page_end: 9,
          page_count: 1,
          citation_label: 'Form W-2 · p. 9',
          key_metrics: {
            wages_minor: 28_000_000,
          },
          excerpt: 'Box 1 Wages, tips, other comp: $280,000.',
        },
        {
          sub_doc_id: 'sub-1099b',
          form_type: 'Form 1099-B',
          category_group: 'portfolio_tax',
          title: 'Form 1099-B Proceeds from Broker Transactions',
          issuer: 'Northstar Brokerage',
          page_start: 12,
          page_end: 14,
          page_count: 3,
          citation_label: 'Form 1099-B · pp. 12–14',
          key_metrics: {
            net_capital_gain_minor: 2_400_000,
          },
          excerpt: 'Long-term covered proceeds and basis summary.',
        },
      ],
      insights: [
        {
          id: 'ins-eff-rate',
          title: 'Combined 24.54% Effective Rate',
          detail: '2025 Federal effective rate 17.21% + CA effective rate 7.33% on $315,000 AGI.',
          tone: 'info',
          citation_label: 'Form 1040 · pp. 1–2',
          sub_doc_id: 'sub-1040',
          page_start: 1,
        },
      ],
      validation_warnings: [
        {
          code: 'FILED_RETURN_CA_IMPLAUSIBLY_LOW_TAX',
          message: 'CA effective tax rate is implausibly low for high AGI — please inspect CA Form 540.',
          severity: 'high',
        },
      ],
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/household/summary')) {
        return new Response(
          JSON.stringify({
            household: { id: 'hh-1', name: 'Rivera Household', base_currency: 'USD' },
            active_user_id: 'u-1',
            members: [
              {
                id: 'u-1',
                household_id: 'hh-1',
                email: 'alex@synthetic.example',
                display_name: 'Alex Rivera',
                role: 'primary',
              },
            ],
            policy: { default_visibility: 'household', joint_in_individual_views: 'include' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/profile')) {
        const yr = url.includes('tax_year=2025') ? 2025 : 2026;
        return new Response(
          JSON.stringify({
            tax_year: yr,
            filing_status: 'mfj',
            state: 'CA',
            dependents_count: 0,
            other_income_minor: 0,
            itemized_deductions_minor: 3_150_000,
            prior_year_fed_tax_minor: 5_420_000,
            prior_year_ca_tax_minor: 2_310_000,
            quarterly_payments_made_minor: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/paystubs')) {
        return new Response(JSON.stringify({ paystubs: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/tax/estimate')) {
        const is2025 = url.includes('tax_year=2025');
        return new Response(
          JSON.stringify({
            status: 'ok',
            tax_year: is2025 ? 2025 : 2026,
            filing_status: 'mfj',
            state: {
              label: 'California FTB',
              state_code: 'CA',
              period_label: is2025 ? '2025 Filed' : '2026 Est.',
              taxable_income_minor: 28_350_000,
              estimated_tax_minor: 2_310_000,
              taxes_paid_minor: 2_150_000,
              effective_rate_bps: 733,
              balance_due_minor: 160_000,
              next_due_date: '2026-04-15',
            },
            annualized_gross_minor: 31_500_000,
            pretax_deductions_minor: 2_350_000,
            agi_minor: 31_500_000,
            fed_taxable_income_minor: 28_350_000,
            ca_taxable_income_minor: 28_350_000,
            fed_liability_minor: 5_420_000,
            ca_liability_minor: 2_310_000,
            total_liability_minor: 7_730_000,
            projected_fed_withheld_minor: 5_800_000,
            projected_ca_withheld_minor: 2_150_000,
            projected_total_withheld_minor: 7_950_000,
            net_balance_due_minor: -220_000,
            safe_harbor_target_minor: 8_503_000,
            safe_harbor_gap_minor: 553_000,
            quarterly_schedule: [],
            data_source: is2025 ? 'filed_return' : 'paystubs',
            income_reconciliation: is2025
              ? {
                  status: 'filed_return',
                  cashflow_stream_count: 2,
                  cashflow_annual_gross_minor: 31_500_000,
                  tax_source_count: 1,
                  tax_annual_gross_minor: 31_500_000,
                  gap_minor: 0,
                  summary: 'Derived from filed 2025 tax return actuals.',
                  action_label: null,
                  action_route: null,
                }
              : null,
            filed_return: is2025 ? filedReturn2025 : null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <TaxPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      // Switch selector to Tax Year 2025
      fireEvent.change(screen.getByLabelText('Tax Year'), { target: { value: '2025' } });

      const card = await screen.findByTestId('filed-return-card');
      expect(screen.getByText('Filed 2025 Tax Position')).toBeInTheDocument();
      expect(screen.queryByTestId('income-reconciliation-banner')).not.toBeInTheDocument();
      expect(card).toHaveTextContent('Filed 2025 Tax Return & Supporting Packet');
      expect(screen.getByTestId('filed-return-rsi-warnings')).toHaveTextContent(
        'CA effective tax rate is implausibly low for high AGI',
      );
      expect(screen.getByRole('button', { name: 'Inspect Packet PDF' })).toBeInTheDocument();
      expect(screen.getByTestId('filed-fed-agi')).toHaveTextContent('$315,000');
      expect(screen.getByTestId('filed-fed-tax')).toHaveTextContent('$54,200');
      expect(screen.getByTestId('filed-ca-tax')).toHaveTextContent('$23,100');
      expect(screen.getByTestId('filed-refund-owed')).toHaveTextContent('$2,200');
      expect(screen.getByTestId('filed-safe-harbor')).toHaveTextContent('$85,030');

      // Insight citation pill links directly to the PDF page anchor
      const citationLink = screen.getByTestId('insight-citation-ins-eff-rate');
      expect(citationLink).toHaveTextContent('Form 1040 · pp. 1–2');
      expect(citationLink).toHaveAttribute('href', '/api/v1/documents/doc-tax-2025/content#page=1');

      // v3.0.1: Suppresses "Profile incomplete" W-2 nag on filed years and shows Derived badge
      expect(screen.queryByTestId('tax-needs-setup-banner')).toBeNull();
      expect(screen.getByTestId('derived-from-filed-return-badge')).toHaveTextContent(
        'Derived from Filed 2025 Return Actuals',
      );

      // v3.0.1: Sub-documents are collapsed by default until expanded
      expect(screen.getByTestId('tax-subdocs-collapsed-summary')).toHaveTextContent(
        '4 supporting sub-documents identified',
      );
      expect(screen.queryByTestId('tax-subdoc-sub-1040')).toBeNull();

      // Expand sub-documents inspector
      fireEvent.click(screen.getByTestId('expand-tax-subdocs-btn'));

      // All 4 sub-documents visible after expanding
      expect(card).toHaveTextContent('Identified Sub-Documents (4)');
      expect(screen.getByTestId('tax-subdoc-sub-1040')).toBeInTheDocument();
      expect(screen.getByTestId('tax-subdoc-sub-ca540')).toBeInTheDocument();
      expect(screen.getByTestId('tax-subdoc-sub-w2')).toBeInTheDocument();
      expect(screen.getByTestId('tax-subdoc-sub-1099b')).toBeInTheDocument();
      expect(screen.getByTestId('open-subdoc-page-sub-ca540')).toHaveAttribute(
        'href',
        '/api/v1/documents/doc-tax-2025/content#page=5',
      );

      // Expand excerpt on Form W-2
      fireEvent.click(screen.getAllByText('Show excerpt')[2]!);
      expect(card).toHaveTextContent('Box 1 Wages, tips, other comp: $280,000.');

      // Filter to California only
      const filterBar = screen.getByTestId('tax-subdoc-filters');
      fireEvent.click(filterBar.querySelectorAll('button')[2]!); // California
      expect(screen.queryByTestId('tax-subdoc-sub-1040')).toBeNull();
      expect(screen.getByTestId('tax-subdoc-sub-ca540')).toBeInTheDocument();

      // Filter to Portfolio & Deductions
      fireEvent.click(filterBar.querySelectorAll('button')[4]!);
      expect(screen.getByTestId('tax-subdoc-sub-1099b')).toBeInTheDocument();

      // Search box filters sub-documents
      fireEvent.click(filterBar.querySelectorAll('button')[0]!); // All
      fireEvent.change(screen.getByTestId('tax-subdoc-search'), { target: { value: 'Northstar' } });
      expect(screen.getByTestId('tax-subdoc-sub-1099b')).toBeInTheDocument();
      expect(screen.queryByTestId('tax-subdoc-sub-1040')).toBeNull();

      // Privacy mode masks filed return actuals
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(screen.getByTestId('filed-fed-agi')).not.toHaveTextContent('$315,000');
    } finally {
      qc.clear();
    }
  });

  it('v3.0.1: keeps Profile incomplete W-2 prompt on unfiled years without filed_return', async () => {
    useUiStore.setState({ privacyMode: false });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/household/summary')) {
        return new Response(
          JSON.stringify({
            household: { id: 'hh-1', name: 'Chen Household', base_currency: 'USD' },
            active_user_id: 'u-1',
            members: [
              { id: 'u-1', household_id: 'hh-1', email: 'alex@synthetic.example', display_name: 'Alex Chen', role: 'primary' },
            ],
            policy: { default_visibility: 'household', joint_in_individual_views: 'include' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/profile')) {
        return new Response(
          JSON.stringify({
            tax_year: 2026,
            filing_status: 'mfj',
            state: 'CA',
            dependents_count: 0,
            other_income_minor: 0,
            itemized_deductions_minor: 0,
            prior_year_fed_tax_minor: 0,
            prior_year_ca_tax_minor: 0,
            quarterly_payments_made_minor: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/paystubs')) {
        return new Response(JSON.stringify({ paystubs: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/tax/estimate')) {
        return new Response(
          JSON.stringify({
            status: 'needs_setup',
            tax_year: 2026,
            filing_status: 'mfj',
            state: 'CA',
            annualized_gross_minor: 0,
            pretax_deductions_minor: 0,
            agi_minor: 0,
            fed_taxable_income_minor: 0,
            ca_taxable_income_minor: 0,
            fed_liability_minor: 0,
            ca_liability_minor: 0,
            total_liability_minor: 0,
            projected_fed_withheld_minor: 0,
            projected_ca_withheld_minor: 0,
            projected_total_withheld_minor: 0,
            net_balance_due_minor: 0,
            safe_harbor_target_minor: 0,
            safe_harbor_gap_minor: 0,
            quarterly_schedule: [],
            filed_return: null,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <TaxPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('tax-needs-setup-banner')).toHaveTextContent(
        'Profile incomplete:',
      );
      expect(screen.queryByTestId('derived-from-filed-return-badge')).toBeNull();
    } finally {
      qc.clear();
    }
  });

  it('v3.15.0: InfoTooltip on FederalStateTaxCard opens on tap/click and closes on re-tap or Escape', () => {
    render(
      <FederalStateTaxCard
        estimate={{
          status: 'ok',
          tax_year: 2026,
          filing_status: 'mfj',
          state: {
            label: 'California FTB',
            state_code: 'CA',
            period_label: 'Jan 2026 - Dec 2026',
            taxable_income_minor: 20_000_000,
            estimated_tax_minor: 1_500_000,
            taxes_paid_minor: 1_400_000,
            effective_rate_bps: 750,
            balance_due_minor: 100_000,
            next_due_date: '2027-01-15',
          },
          annualized_gross_minor: 23_000_000,
          pretax_deductions_minor: 1_500_000,
          agi_minor: 21_500_000,
          fed_taxable_income_minor: 18_500_000,
          ca_taxable_income_minor: 20_000_000,
          fed_liability_minor: 3_000_000,
          ca_liability_minor: 1_500_000,
          total_liability_minor: 4_500_000,
          projected_fed_withheld_minor: 2_800_000,
          projected_ca_withheld_minor: 1_400_000,
          projected_total_withheld_minor: 4_200_000,
          net_balance_due_minor: 300_000,
          safe_harbor_target_minor: 4_950_000,
          safe_harbor_gap_minor: 750_000,
          quarterly_schedule: [],
        }}
      />,
    );

    const trigger = screen.getByTestId('tax-info-0');
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('tooltip')).toBeNull();

    // v3.16.0: State code is inline inside the segmented control label with zero extra vertical row
    const stateTabBtn = screen.getByRole('radio', { name: 'State (CA)' });
    expect(stateTabBtn).toBeInTheDocument();
    fireEvent.click(stateTabBtn);
    expect(screen.queryByText(/^CA$/)).toBeNull();
    fireEvent.click(screen.getByRole('radio', { name: 'Federal' }));

    // Tap/click opens tooltip
    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    const tip = screen.getByRole('tooltip');
    expect(tip).toHaveTextContent(/AGI minus standard\/itemized deduction/i);

    // Click again closes tooltip
    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('tooltip')).toBeNull();

    // Re-open and press Escape closes tooltip
    fireEvent.click(trigger);
    expect(screen.getByRole('tooltip')).toBeInTheDocument();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('tooltip')).toBeNull();
  });

  it('v3.15.0: renders Tax Income & YTD Breakdown with 2 Included and 1 Superseded YTD summaries plus Ingested Paystubs badges', async () => {
    useUiStore.setState({ privacyMode: false });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/household/summary')) {
        return new Response(
          JSON.stringify({
            household: { id: 'hh-1', name: 'Synthetic Household', base_currency: 'USD' },
            active_user_id: 'u-1',
            members: [
              { id: 'u-1', household_id: 'hh-1', email: 'a@synthetic.example', display_name: 'Partner A', role: 'primary' },
              { id: 'u-2', household_id: 'hh-1', email: 'b@synthetic.example', display_name: 'Partner B', role: 'partner' },
            ],
            policy: { default_visibility: 'household', joint_in_individual_views: 'include' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/profile')) {
        return new Response(
          JSON.stringify({
            tax_year: 2026,
            filing_status: 'mfj',
            state: 'CA',
            dependents_count: 0,
            other_income_minor: 500_000,
            itemized_deductions_minor: 0,
            prior_year_fed_tax_minor: 0,
            prior_year_ca_tax_minor: 0,
            quarterly_payments_made_minor: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/paystubs')) {
        return new Response(
          JSON.stringify({
            paystubs: [
              {
                id: 'ps-a-new',
                partner_user_id: 'u-1',
                partner_name: 'Partner A',
                source_type: 'pdf_upload',
                employer_name: 'Acme Corp',
                pay_date: '2026-11-15',
                tax_year: 2026,
                is_full_year_summary: false,
                ytd_gross_minor: 15_000_000,
                ytd_fed_withheld_minor: 2_600_000,
                ytd_ca_withheld_minor: 950_000,
                ytd_pretax_401k_minor: 2_000_000,
                ytd_pretax_hsa_minor: 300_000,
                ytd_529_minor: 0,
                pay_periods_per_year: 24,
                periods_elapsed: 21,
              },
              {
                id: 'ps-a-old',
                partner_user_id: 'u-1',
                partner_name: 'Partner A',
                source_type: 'pdf_upload',
                employer_name: 'Acme Corp',
                pay_date: '2026-10-15',
                tax_year: 2026,
                is_full_year_summary: false,
                ytd_gross_minor: 13_500_000,
                ytd_fed_withheld_minor: 2_300_000,
                ytd_ca_withheld_minor: 850_000,
                ytd_pretax_401k_minor: 1_800_000,
                ytd_pretax_hsa_minor: 250_000,
                ytd_529_minor: 0,
                pay_periods_per_year: 24,
                periods_elapsed: 19,
              },
              {
                id: 'ps-b-new',
                partner_user_id: 'u-2',
                partner_name: 'Partner B',
                source_type: 'pdf_upload',
                employer_name: 'Globex LLC',
                pay_date: '2026-12-31',
                tax_year: 2026,
                is_full_year_summary: true,
                ytd_gross_minor: 12_000_000,
                ytd_fed_withheld_minor: 2_100_000,
                ytd_ca_withheld_minor: 750_000,
                ytd_pretax_401k_minor: 1_500_000,
                ytd_pretax_hsa_minor: 0,
                ytd_529_minor: 0,
                pay_periods_per_year: 26,
                periods_elapsed: 26,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/estimate')) {
        return new Response(
          JSON.stringify({
            status: 'ok',
            tax_year: 2026,
            filing_status: 'mfj',
            state: 'CA',
            state_code: 'CA',
            annualized_gross_minor: 29_500_000,
            pretax_deductions_minor: 3_800_000,
            agi_minor: 25_700_000,
            fed_taxable_income_minor: 22_550_000,
            ca_taxable_income_minor: 24_000_000,
            fed_liability_minor: 4_100_000,
            ca_liability_minor: 1_800_000,
            total_liability_minor: 5_900_000,
            projected_fed_withheld_minor: 4_700_000,
            projected_ca_withheld_minor: 1_700_000,
            projected_total_withheld_minor: 6_400_000,
            net_balance_due_minor: -500_000,
            safe_harbor_target_minor: 6_490_000,
            safe_harbor_gap_minor: 90_000,
            quarterly_schedule: [],
            filed_return: null,
            income_breakdown: {
              included_paystubs: [
                {
                  id: 'ps-a-new',
                  partner_user_id: 'u-1',
                  partner_name: 'Partner A',
                  employer_name: 'Acme Corp',
                  pay_date: '2026-11-15',
                  tax_year: 2026,
                  source_type: 'pdf_upload',
                  is_full_year_summary: false,
                  pay_periods_per_year: 24,
                  periods_elapsed: 21,
                  annualization_mode: 'annualized',
                  ytd_gross_minor: 15_000_000,
                  counted_gross_minor: 17_000_000,
                  counted_pretax_minor: 2_300_000,
                  counted_fed_withheld_minor: 2_600_000,
                  counted_state_withheld_minor: 950_000,
                },
                {
                  id: 'ps-b-new',
                  partner_user_id: 'u-2',
                  partner_name: 'Partner B',
                  employer_name: 'Globex LLC',
                  pay_date: '2026-12-31',
                  tax_year: 2026,
                  source_type: 'pdf_upload',
                  is_full_year_summary: true,
                  pay_periods_per_year: 26,
                  periods_elapsed: 26,
                  annualization_mode: 'as_is',
                  ytd_gross_minor: 12_000_000,
                  counted_gross_minor: 12_000_000,
                  counted_pretax_minor: 1_500_000,
                  counted_fed_withheld_minor: 2_100_000,
                  counted_state_withheld_minor: 750_000,
                },
              ],
              superseded_paystubs: [
                {
                  id: 'ps-a-old',
                  partner_user_id: 'u-1',
                  partner_name: 'Partner A',
                  employer_name: 'Acme Corp',
                  pay_date: '2026-10-15',
                  tax_year: 2026,
                  ytd_gross_minor: 13_500_000,
                  reason: 'superseded_by_newer',
                  superseded_by_id: 'ps-a-new',
                },
              ],
              other_income_minor: 500_000,
              w2_gross_total_minor: 29_000_000,
              total_gross_minor: 29_500_000,
              pretax_fed_minor: 3_800_000,
              pretax_state_minor: 3_500_000,
              fed_deduction_minor: 3_150_000,
              fed_deduction_type: 'standard',
              selection_rule: 'Latest YTD summary per partner for the selected tax year',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <TaxPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const breakdown = await screen.findByTestId('tax-income-breakdown');
      expect(breakdown).toHaveTextContent('Income & YTD Sources Used for 2026 Taxes');
      expect(breakdown).toHaveTextContent('Latest YTD summary per partner for the selected tax year');
      expect(screen.getByTestId('breakdown-included-ps-a-new')).toHaveTextContent('Annualized (21/24)');
      expect(screen.getByTestId('breakdown-included-ps-b-new')).toHaveTextContent('Full-Year');
      expect(screen.getByTestId('breakdown-superseded-ps-a-old')).toHaveTextContent('Superseded');
      expect(breakdown).toHaveTextContent('Excluded / Superseded (1)');
      expect(breakdown).toHaveTextContent('Other Income (Profile)');
      expect(breakdown).toHaveTextContent('$295,000');

      // Ingested Paystubs list shows status badges
      expect(screen.getByTestId('ingested-paystub-ps-a-new')).toHaveTextContent('Included in 2026');
      expect(screen.getByTestId('ingested-paystub-ps-b-new')).toHaveTextContent('Included in 2026');
      expect(screen.getByTestId('ingested-paystub-ps-a-old')).toHaveTextContent('Superseded');
    } finally {
      qc.clear();
    }
  });

  it('renders Estimated Refund, TaxIntelligencePanel tabs (Insights, Sandbox, Form Trace), Split Safe Harbor, and Privacy Mode masking', async () => {
    const scenarioCalls: Array<{ url: string; body: unknown }> = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof Request ? input.url : String(input);
      if (url.includes('/api/v1/household/summary')) {
        return new Response(
          JSON.stringify({ members: [{ id: 'u-1', display_name: 'Partner A' }], scope: 'household' }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/jurisdictions')) {
        return new Response(
          JSON.stringify({
            filing_statuses: [{ code: 'mfj', label: 'Married Filing Jointly', short_label: 'MFJ' }],
            states: [{ code: 'CA', name: 'California', agency: 'FTB', tax_type: 'progressive', hsa_conforms: false, has_sdi_vpdi: true }],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/profile')) {
        return new Response(
          JSON.stringify({
            tax_year: 2026,
            filing_status: 'mfj',
            state: 'CA',
            dependents_count: 0,
            other_income_minor: 0,
            itemized_deductions_minor: 0,
            prior_year_fed_tax_minor: 11_000_000,
            prior_year_ca_tax_minor: 3_500_000,
            quarterly_payments_made_minor: 0,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/paystubs')) {
        return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      const baseEstimate = {
        tax_year: 2026,
        filing_status: 'mfj',
        state: 'CA',
        state_agency: 'FTB',
        annualized_gross_minor: 110_000_000,
        pretax_deductions_minor: 5_000_000,
        agi_minor: 105_000_000,
        fed_taxable_income_minor: 101_850_000,
        ca_taxable_income_minor: 103_900_000,
        fed_liability_minor: 11_000_000,
        ca_liability_minor: 3_500_000,
        state_liability_minor: 3_500_000,
        total_liability_minor: 14_500_000,
        projected_fed_withheld_minor: 11_500_000,
        projected_ca_withheld_minor: 3_800_000,
        projected_state_withheld_minor: 3_800_000,
        projected_total_withheld_minor: 15_300_000,
        safe_harbor_target_minor: 13_050_000,
        safe_harbor_gap_minor: 0,
        net_balance_due_minor: -800_000,
        prior_year_source: 'filed_return',
        federal_safe_harbor: {
          target_minor: 10_000_000,
          paid_minor: 11_500_000,
          gap_minor: 0,
          rule_used: '110% prior year',
        },
        state_safe_harbor: {
          target_minor: 3_150_000,
          paid_minor: 3_800_000,
          gap_minor: 0,
          rule_used: '90% current year',
          ca_high_income_disallowed: true,
        },
        marginal_rates: {
          fed_ordinary_marginal_bps: 2400,
          fed_ltcg_marginal_bps: 1500,
          state_marginal_bps: 930,
          niit_marginal_bps: 380,
          addl_medicare_marginal_bps: 0,
          combined_ordinary_marginal_bps: 3710,
          combined_ltcg_marginal_bps: 2810,
          fed_bracket_headroom_minor: 4_000_000,
          state_bracket_headroom_minor: 2_500_000,
          fed_bracket_ladder: [
            { rate_bps: 1000, floor_minor: 0, ceiling_minor: 2_385_000, filled_minor: 2_385_000, width_minor: 2_385_000, is_current: false },
            { rate_bps: 2400, floor_minor: 20_670_000, ceiling_minor: 39_460_000, filled_minor: 14_790_000, width_minor: 18_790_000, is_current: true },
          ],
          state_bracket_ladder: [],
        },
        cliff_radar: [
          {
            id: 'niit',
            label: 'NIIT ($250k)',
            status: 'triggered',
            current_minor: 105_000_000,
            threshold_minor: 25_000_000,
            headroom_minor: 0,
            detail: '3.8% Net Investment Income Tax applies above $250k MAGI.',
          },
        ],
        form_trace: {
          federal_form: 'Form 1040',
          federal_lines: [
            { line: 'Line 1a', label: 'Wages, salaries, tips', amount_minor: 110_000_000, source: 'Paystubs', note: null },
            { line: 'Line 11', label: 'Adjusted Gross Income', amount_minor: 105_000_000, source: 'Computed', note: null },
          ],
          state_form: 'CA Form 540',
          state_lines: [
            { line: 'Line 13', label: 'Federal AGI', amount_minor: 105_000_000, source: 'Form 1040', note: null },
            { line: 'Line 19', label: 'CA Taxable Income', amount_minor: 103_900_000, source: 'Computed', note: null },
          ],
        },
        quarterly_schedule: [
          { quarter: 'Q1', due_date: '2026-04-15', recommended_payment_minor: 0, fed_recommended_minor: 0, state_recommended_minor: 0 },
          { quarter: 'Q2', due_date: '2026-06-15', recommended_payment_minor: 0, fed_recommended_minor: 0, state_recommended_minor: 0 },
          { quarter: 'Q3', due_date: '2026-09-15', recommended_payment_minor: 0, fed_recommended_minor: 0, state_recommended_minor: 0 },
          { quarter: 'Q4', due_date: '2027-01-15', recommended_payment_minor: 0, fed_recommended_minor: 0, state_recommended_minor: 0 },
        ],
        deduction_summary: {
          fed_standard_minor: 3_150_000,
          fed_itemized_minor: 2_800_000,
          fed_chosen_type: 'standard',
          salt_cap_minor: 4_000_000,
          salt_capped_loss_minor: 0,
        },
        tax_advantaged_utilization: {
          tax_year: 2026,
          per_partner: [
            {
              partner_user_id: 'u-1',
              partner_name: 'Partner A',
              ee_401k_minor: 1_900_000,
              ee_401k_limit_minor: 2_450_000,
              ee_401k_remaining_minor: 550_000,
              ee_401k_maxed: false,
              aftertax_401k_minor: 500_000,
              remaining_415c_minor: 1_200_000,
              maxed_415c: false,
            },
          ],
          household_hsa: {
            total_hsa_minor: 700_000,
            hsa_limit_minor: 875_000,
            hsa_remaining_minor: 175_000,
            hsa_maxed: false,
          },
        },
      };

      if (url.includes('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/tax/scenario')) {
        const body = init?.body ? JSON.parse(String(init.body)) : null;
        scenarioCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            baseline: {
              agi_minor: baseEstimate.agi_minor,
              fed_liability_minor: baseEstimate.fed_liability_minor,
              state_liability_minor: baseEstimate.state_liability_minor,
              niit_minor: 0,
              total_liability_minor: baseEstimate.total_liability_minor,
              net_balance_due_minor: baseEstimate.net_balance_due_minor,
              effective_rate_bps: 1318,
              combined_ordinary_marginal_bps: 3710,
              marginal_rates: baseEstimate.marginal_rates,
            },
            scenario: {
              agi_minor: baseEstimate.agi_minor - 500_000,
              fed_liability_minor: 10_760_000,
              state_liability_minor: 3_390_000,
              niit_minor: 0,
              total_liability_minor: 14_150_000,
              net_balance_due_minor: -1_150_000,
              effective_rate_bps: 1286,
              combined_ordinary_marginal_bps: 3710,
              marginal_rates: baseEstimate.marginal_rates,
            },
            deltas: {
              fed_tax_delta_minor: -240_000,
              state_tax_delta_minor: -110_000,
              niit_delta_minor: 0,
              total_tax_delta_minor: -350_000,
              net_balance_delta_minor: -350_000,
              effective_rate_delta_bps: -32,
              marginal_rate_delta_bps: 0,
              effective_marginal_rate_on_delta_bps: 3710,
            },
            newly_triggered_cliffs: [
              {
                id: 'niit_38',
                label: 'NIIT ($250k)',
                status: 'triggered',
                current_minor: 105_000_000,
                threshold_minor: 25_000_000,
                headroom_minor: 0,
                detail: '3.8% Net Investment Income Tax applies above $250k MAGI.',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/tax/estimate')) {
        return new Response(
          JSON.stringify(baseEstimate),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    try {
      render(
        <QueryClientProvider client={qc}>
          <TaxPage onNavigate={onNavigate} />
        </QueryClientProvider>,
      );

      const netDue = await screen.findByTestId('tax-net-due');
      expect(netDue).toHaveTextContent('$8,000');
      expect(screen.getByText('Estimated Refund')).toBeInTheDocument();
      expect(screen.getByTestId('safe-harbor-split-pills')).toHaveTextContent('IRS Safe Harbor');
      expect(screen.getByTestId('ca-high-income-safe-harbor-notice')).toHaveTextContent('California $1M+ AGI rule');
      expect(screen.getByTestId('prior-year-auto-linked-pill')).toHaveTextContent('Auto-linked from Filed Return');

      // Tap all 4 KPI cards and verify next-level drawer + Ask Advisor handoff
      fireEvent.click(screen.getByTestId('tax-kpi-gross'));
      expect(screen.getByTestId('tax-kpi-drawer')).toHaveTextContent('Gross Income & AGI Breakdown');
      fireEvent.click(screen.getByTestId('tax-kpi-liability'));
      expect(screen.getByTestId('tax-kpi-drawer')).toHaveTextContent('Tax Liability Breakdown');
      fireEvent.click(screen.getByTestId('tax-kpi-withheld'));
      expect(screen.getByTestId('tax-kpi-drawer')).toHaveTextContent('Withholding & Safe Harbor Split');
      fireEvent.click(screen.getByTestId('tax-kpi-net'));
      expect(screen.getByTestId('tax-kpi-drawer')).toHaveTextContent('Estimated Refund Breakdown');

      // Insights tab
      const panel = screen.getByTestId('tax-intelligence-panel');
      expect(panel).toHaveTextContent('24.00%');
      expect(panel).toHaveTextContent('9.30%');
      expect(panel).toHaveTextContent('NIIT ($250k)');
      expect(screen.queryByRole('radio', { name: 'What-If Sandbox' })).not.toBeInTheDocument();

      // Expand Deduction Strategy & Tax-Advantaged Room cards
      fireEvent.click(screen.getByRole('button', { name: /Deduction Strategy/i }));
      expect(screen.getByTestId('tax-deduction-strategy-details')).toHaveTextContent('$31,500');
      fireEvent.click(screen.getByRole('button', { name: /Tax-Advantaged Room/i }));
      const roomDetails = screen.getByTestId('tax-advantaged-room-details');
      expect(roomDetails).toHaveTextContent('Partner A 401(k) Room');
      expect(roomDetails).toHaveTextContent('$5,500');
      expect(roomDetails).toHaveTextContent('$6,500');

      // Expand Combined Marginal Rates & Bracket Headroom
      fireEvent.click(screen.getByRole('button', { name: /Combined Marginal Rates/i }));
      expect(screen.getByTestId('tax-marginal-rates-details')).toHaveTextContent('Each next $1 of ordinary income');
      fireEvent.click(screen.getByRole('button', { name: /Bracket Headroom to Next Tier/i }));
      expect(screen.getByTestId('tax-bracket-headroom-details')).toHaveTextContent('Federal Bracket Ladder');

      // Expand Cliff Radar card and click Ask Advisor
      fireEvent.click(screen.getByRole('button', { name: /NIIT \(\$250k\)/i }));
      const cliffDetails = screen.getByTestId('cliff-details-niit');
      expect(cliffDetails).toHaveTextContent('$250,000');
      const cliffAskBtn = cliffDetails.querySelector('button');
      expect(cliffAskBtn).not.toBeNull();
      fireEvent.click(cliffAskBtn!);
      expect(useUiStore.getState().pendingAdvisorPrompt).toContain('NIIT ($250k)');
      expect(onNavigate).toHaveBeenCalledWith('advisor');

      // Switch to Form Trace & tap line for Advisor handoff
      fireEvent.click(screen.getByRole('radio', { name: 'Form Trace' }));
      expect(screen.getByTestId('tax-form-trace-card')).toHaveTextContent('Wages, salaries, tips');
      fireEvent.click(screen.getByRole('button', { name: /Wages, salaries, tips/i }));
      expect(screen.getByRole('button', { name: /Ask Advisor about Line 1a/i })).toBeInTheDocument();
      fireEvent.click(screen.getByRole('radio', { name: /CA Form 540/i }));
      expect(screen.getByTestId('tax-form-trace-card')).toHaveTextContent('CA Taxable Income');

      // Privacy Mode masks dollar amounts
      act(() => {
        useUiStore.setState({ privacyMode: true });
      });
      expect(screen.getByTestId('tax-net-due')).not.toHaveTextContent('$8,000');
    } finally {
      act(() => {
        useUiStore.setState({ privacyMode: false });
      });
      qc.clear();
    }
  });
});
