import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DocumentsPage } from '../DocumentsPage';
import { validateImportFile, validateStatementFile } from '../../../lib/csv';

describe('v2.17.0 / v3.15.0 DocumentsPage', () => {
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
      fireEvent.change(input, { target: { value: 'Acme Oct 2026 YTD Summary' } });
      fireEvent.click(screen.getByRole('button', { name: 'Save' }));

      await waitFor(() => {
        expect(patchCalls).toHaveLength(1);
        expect(patchCalls[0]?.body).toEqual({ title: 'Acme Oct 2026 YTD Summary' });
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

  it('v3.15.0: removes VaultAskBar, hides upload inputs by default, auto-uploads on drop, and expands Options on toggle', async () => {
    const xlsxFile = new File([new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3])], 'ledger.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    });
    expect(validateImportFile(xlsxFile)).toBeNull();
    expect(validateStatementFile(xlsxFile)).toBeNull();

    const batchUploads: string[] = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/documents/upload-batch')) {
        batchUploads.push(url);
        return new Response(
          JSON.stringify({
            total: 1,
            succeeded: 1,
            failed: 0,
            skipped_duplicates: 0,
            results: [
              {
                filename: 'ledger.xlsx',
                status: 'uploaded',
                detected_category: 'bank_credit_statements',
              },
            ],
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

      // VaultAskBar is completely absent on DocumentsPage
      expect(screen.queryByText(/Ask Your Financial Vault/i)).toBeNull();

      // Zero upload text inputs, selects, date pickers, or upload submit button visible by default
      expect(screen.queryByLabelText('Title (optional)')).toBeNull();
      expect(screen.queryByLabelText('Category')).toBeNull();
      expect(screen.queryByLabelText('Document Date')).toBeNull();
      expect(screen.queryByTestId('vault-upload-btn')).toBeNull();

      // Dropping a file in zero-input mode auto-uploads immediately
      fireEvent.drop(dropzone, { dataTransfer: { files: [xlsxFile] } });
      await waitFor(() => {
        expect(batchUploads).toHaveLength(1);
      });
      expect(await screen.findByTestId('batch-upload-results')).toHaveTextContent('ledger.xlsx');
      expect(screen.queryByRole('alert')).toBeNull();

      // Toggling Options reveals optional metadata fields + explicit Upload button
      fireEvent.click(screen.getByTestId('vault-upload-options-toggle'));
      expect(screen.getByLabelText('Title (optional)')).toBeInTheDocument();
      expect(screen.getByLabelText('Category')).toBeInTheDocument();
      expect(screen.getByLabelText('Document Date')).toBeInTheDocument();
      expect(screen.getByTestId('vault-upload-btn')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });

  it('v3.15.0: renders visual preview thumbnail, opens modal on click, simplifies Add Note drawer, and keeps Tax Packet drawer', async () => {
    const notePosts: Array<{ url: string; body: unknown }> = [];
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/api/v1/auth/csrf')) {
        return new Response(JSON.stringify({ csrf_token: 'test-csrf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (method === 'POST' && url.endsWith('/api/v1/documents/doc-tax-2025/notes')) {
        const body = JSON.parse(String(init?.body ?? '{}'));
        notePosts.push({ url, body });
        return new Response(
          JSON.stringify({
            id: 'note-1',
            note_text: body.note_text,
            directive_tag: body.directive_tag,
            author_user_id: 'user-1',
            created_at: '2026-04-16T00:00:00Z',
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
      if (url.endsWith('/api/v1/documents/doc-tax-2025')) {
        return new Response(
          JSON.stringify({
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
            has_raw_file: true,
            notes_count: 0,
            notes: [],
            routed_targets: ['rag', 'tax'],
            pending_clarifications: [],
            raw_text: 'Synthetic Form 1040 preview text',
            created_at: '2026-04-15T00:00:00Z',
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
                has_raw_file: true,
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

      // Default preview thumbnail renders and opens DocumentPreviewModal on click
      const thumb = await screen.findByTestId('doc-preview-thumb-doc-tax-2025');
      expect(thumb).toBeInTheDocument();
      expect(screen.getByTestId('tax-linked-badge-doc-tax-2025')).toHaveTextContent(
        'Linked to Tax 2025',
      );

      // Note input is hidden by default
      expect(screen.queryByPlaceholderText('Add a note…')).toBeNull();
      expect(screen.queryByTestId('note-drawer-doc-tax-2025')).toBeNull();

      // Clicking toggle-note reveals simplified single-line input with no directive dropdown
      fireEvent.click(screen.getByTestId('toggle-note-doc-tax-2025'));
      const noteInput = screen.getByPlaceholderText('Add a note…');
      expect(noteInput).toBeInTheDocument();
      expect(screen.queryByText('General Note')).toBeNull();

      fireEvent.change(noteInput, { target: { value: 'Filed jointly before April deadline' } });
      fireEvent.click(screen.getByTestId('save-note-doc-tax-2025'));
      await waitFor(() => {
        expect(notePosts).toHaveLength(1);
        expect(notePosts[0]?.body).toEqual({
          note_text: 'Filed jointly before April deadline',
          directive_tag: 'general',
        });
      });

      // Tax packet drawer toggles cleanly
      const toggleBtn = screen.getByTestId('tax-packet-toggle-doc-tax-2025');
      expect(toggleBtn).toHaveTextContent('Sub-Documents & Insights (2 forms · Tax 2025)');
      fireEvent.click(toggleBtn);
      const drawer = await screen.findByTestId('tax-packet-drawer-doc-tax-2025');
      expect(drawer).toHaveTextContent('Form 1040 Individual Return');
      expect(drawer).toHaveTextContent('CA Form 540 Resident Return');
      expect(drawer).toHaveTextContent('Safe Harbor Updated');

      // Clicking preview thumbnail opens DocumentPreviewModal
      fireEvent.click(thumb);
      expect(await screen.findByRole('dialog')).toBeInTheDocument();
    } finally {
      fetchSpy.mockRestore();
      qc.clear();
    }
  });
});
