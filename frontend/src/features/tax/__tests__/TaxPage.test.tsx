import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { TaxPage } from '../TaxPage';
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
            filed_return: is2025 ? filedReturn2025 : null,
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
          <TaxPage />
        </QueryClientProvider>,
      );

      // Switch selector to Tax Year 2025
      fireEvent.change(screen.getByLabelText('Tax Year'), { target: { value: '2025' } });

      const card = await screen.findByTestId('filed-return-card');
      expect(card).toHaveTextContent('Filed 2025 Tax Return & Supporting Packet');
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
    try {
      render(
        <QueryClientProvider client={qc}>
          <TaxPage />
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
});
