import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DocumentsPage } from '../DocumentsPage';
import { validateImportFile, validateStatementFile } from '../../../lib/csv';

describe('v2.17.0 DocumentsPage inline rename', () => {
  it('renames a document via PATCH /api/v1/documents/{id}', async () => {
    const patchCalls: Array<{ url: string; body: unknown }> = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'PATCH' && url.endsWith('/api/v1/documents/doc-1')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        patchCalls.push({ url, body });
        return new Response(
          JSON.stringify({
            id: 'doc-1',
            household_id: 'hh-1',
            owner_user_id: 'user-1',
            series_key: 'paystub-2026',
            title: body.title,
            category: 'paystubs_w2',
            document_date: '2026-10-31',
            version_number: 1,
            filename: 'ytd.pdf',
            file_ext: 'pdf',
            sha256: 'abc123',
            byte_size: 1024,
            visibility: 'household',
            notes_count: 0,
            notes: [],
            routed_targets: [],
            pending_clarifications: [],
            created_at: '2026-10-31T00:00:00Z',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/documents')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            documents: [
              {
                id: 'doc-1',
                household_id: 'hh-1',
                owner_user_id: 'user-1',
                series_key: 'paystub-2026',
                title: 'Old Paystub Title',
                category: 'paystubs_w2',
                document_date: '2026-10-31',
                version_number: 1,
                filename: 'ytd.pdf',
                file_ext: 'pdf',
                sha256: 'abc123',
                byte_size: 1024,
                visibility: 'household',
                notes_count: 0,
                notes: [],
                routed_targets: [],
                pending_clarifications: [],
                created_at: '2026-10-31T00:00:00Z',
              },
            ],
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
          <DocumentsPage currentUserId="user-1" />
        </QueryClientProvider>,
      );

      const renameBtn = await screen.findByTestId('rename-doc-doc-1');
      fireEvent.click(renameBtn);

      const input = screen.getByLabelText('Rename Old Paystub Title');
      fireEvent.change(input, { target: { value: 'Google Oct 2026 YTD Summary' } });
      fireEvent.click(screen.getByRole('button', { name: 'Save' }));

      await waitFor(() => {
        expect(patchCalls).toHaveLength(1);
        expect(patchCalls[0]?.body).toEqual({ title: 'Google Oct 2026 YTD Summary' });
      });
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.18.0: shows Re-analyze button per uploaded document and posts to /api/v1/documents/{id}/reanalyze', async () => {
    const reanalyzeCalls: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/documents/doc-1/reanalyze')) {
        reanalyzeCalls.push(url);
        return new Response(
          JSON.stringify({
            scanned: 1,
            updated: 1,
            skipped: 0,
            routed_counts: { tax: 0, cashflow: 1, portfolio: 0, transactions: 0, forecast: 0 },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/documents')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            documents: [
              {
                id: 'doc-1',
                household_id: 'hh-1',
                owner_user_id: 'user-1',
                series_key: 'paystub-2026',
                title: 'Synthetic UKG YTD Summary',
                category: 'paystubs_w2',
                document_date: '2026-11-28',
                version_number: 1,
                filename: 'ytd.pdf',
                file_ext: 'pdf',
                sha256: 'abc123',
                byte_size: 1024,
                visibility: 'household',
                notes_count: 0,
                notes: [],
                routed_targets: [],
                pending_clarifications: [],
                created_at: '2026-11-28T00:00:00Z',
              },
            ],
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
          <DocumentsPage currentUserId="user-1" />
        </QueryClientProvider>,
      );

      const reanalyzeBtn = await screen.findByTestId('reanalyze-doc-doc-1');
      expect(reanalyzeBtn).toBeVisible();
      expect(reanalyzeBtn).toHaveTextContent('Re-analyze');

      fireEvent.click(reanalyzeBtn);

      await waitFor(() => {
        expect(reanalyzeCalls).toHaveLength(1);
      });
      expect(await screen.findByTestId('reanalyze-summary-banner')).toHaveTextContent(
        'Re-analyzed 1 document(s) (1 updated)',
      );
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.23.0: accepts .xlsx uploads in DocumentsPage dropzone and client-side validators', async () => {
    const xlsxFile = new File([new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3])], 'ledger.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    });
    expect(validateImportFile(xlsxFile)).toBeNull();
    expect(validateStatementFile(xlsxFile)).toBeNull();

    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/documents')) {
        return new Response(JSON.stringify({ scope: 'household', documents: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentsPage currentUserId="user-1" />
        </QueryClientProvider>,
      );

      const dropzone = await screen.findByTestId('vault-doc-dropzone');
      const fileInput = dropzone.querySelector('input[type="file"]') as HTMLInputElement | null;
      expect(fileInput).not.toBeNull();
      expect(fileInput?.getAttribute('accept')).toContain('.xlsx');

      fireEvent.drop(dropzone, { dataTransfer: { files: [xlsxFile] } });
      expect(await screen.findByTestId('queued-files-list')).toHaveTextContent('ledger.xlsx');
      expect(screen.queryByRole('alert')).toBeNull();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v2.27.0: renders Linked to Tax badge, collapsible Sub-Documents drawer, and citation_label in VaultAskBar', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/v1/documents/ask') && method === 'POST') {
        return new Response(
          JSON.stringify({
            query: 'What was CA total tax?',
            scope: 'household',
            answer: 'Your 2025 California total tax was $23,100 on CA Form 540.',
            citations: [
              {
                document_id: 'doc-tax-2025',
                title: '2025 Synthetic Tax Packet',
                category: 'tax_returns',
                document_date: '2026-04-15',
                version_number: 1,
                section_label: 'CA Form 540 · pp. 5–7',
                citation_label: '2025 Synthetic Tax Packet › CA Form 540 · pp. 5–7',
                page_start: 5,
                snippet: 'CA Form 540 Total Tax $23,100',
                score: 4.2,
                is_user_note: false,
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/documents')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            documents: [
              {
                id: 'doc-tax-2025',
                household_id: 'hh-1',
                owner_user_id: 'user-1',
                series_key: 'tax-return-2025',
                title: '2025 Synthetic Tax Packet',
                category: 'tax_returns',
                document_date: '2026-04-15',
                version_number: 1,
                filename: 'tax-2025.pdf',
                file_ext: 'pdf',
                sha256: 'def456',
                byte_size: 4096,
                visibility: 'household',
                notes_count: 0,
                notes: [],
                routed_targets: ['rag', 'tax'],
                pending_clarifications: [],
                structured_summary: {
                  tax_year: 2025,
                  tax_packet: {
                    tax_year: 2025,
                    page_count: 7,
                    actuals: { ca_total_tax_minor: 2_310_000 },
                    sub_documents: [
                      {
                        sub_doc_id: 'sub-1040',
                        form_type: 'Form 1040',
                        category_group: 'federal_return',
                        title: 'Form 1040 Individual Return',
                        issuer: 'IRS',
                        page_start: 1,
                        page_end: 2,
                        citation_label: 'Form 1040 · pp. 1–2',
                        key_metrics: { fed_agi_minor: 31_500_000 },
                        excerpt: 'AGI $315,000.',
                      },
                      {
                        sub_doc_id: 'sub-ca540',
                        form_type: 'CA Form 540',
                        category_group: 'state_return',
                        title: 'CA Form 540 Resident Return',
                        issuer: 'CA FTB',
                        page_start: 5,
                        page_end: 7,
                        citation_label: 'CA Form 540 · pp. 5–7',
                        key_metrics: { ca_total_tax_minor: 2_310_000 },
                        excerpt: 'CA total tax $23,100.',
                      },
                    ],
                    insights: [
                      {
                        id: 'ins-1',
                        title: 'Safe Harbor Updated',
                        detail: '2026 safe harbor updated from 2025 actuals.',
                        tone: 'positive',
                        citation_label: 'Form 1040 · pp. 1–2',
                        page_start: 1,
                      },
                    ],
                  },
                },
                created_at: '2026-04-15T00:00:00Z',
              },
            ],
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
          <DocumentsPage currentUserId="user-1" />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('tax-linked-badge-doc-tax-2025')).toHaveTextContent(
        'Linked to Tax 2025',
      );
      const toggleBtn = screen.getByTestId('tax-packet-toggle-doc-tax-2025');
      expect(toggleBtn).toHaveTextContent('Sub-Documents & Insights (2 forms · Tax 2025)');
      expect(screen.queryByTestId('tax-packet-drawer-doc-tax-2025')).toBeNull();

      fireEvent.click(toggleBtn);
      const drawer = await screen.findByTestId('tax-packet-drawer-doc-tax-2025');
      expect(drawer).toHaveTextContent('Form 1040 Individual Return');
      expect(drawer).toHaveTextContent('CA Form 540 Resident Return');
      expect(drawer).toHaveTextContent('Safe Harbor Updated');

      // Ask a question in VaultAskBar and verify citation_label renders
      const askInput = screen.getByPlaceholderText(/What was my YTD 401k contribution/i);
      fireEvent.change(askInput, { target: { value: 'What was CA total tax?' } });
      fireEvent.submit(askInput.closest('form')!);
      const askAnswer = await screen.findByTestId('vault-ask-result');
      expect(askAnswer).toHaveTextContent('2025 Synthetic Tax Packet › CA Form 540 · pp. 5–7');
      expect(askAnswer).toHaveTextContent('p.5');
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
