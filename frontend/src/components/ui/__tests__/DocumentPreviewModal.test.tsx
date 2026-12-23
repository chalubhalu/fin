import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { DocumentPreviewModal } from '../DocumentPreviewModal';

function makePreviewDoc(overrides: Record<string, unknown>) {
  return {
    id: 'doc-1',
    title: 'Sample Document',
    category: 'other',
    document_date: '2026-11-30',
    version_number: 1,
    filename: 'sample.txt',
    file_ext: '.txt',
    byte_size: 1024,
    visibility: 'household',
    has_raw_file: true,
    mime_type: 'text/plain',
    structured_summary: null,
    notes: [],
    chunks: [],
    ...overrides,
  };
}

describe('v3.3.1 DocumentPreviewModal non-PDF document preview', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders image preview directly via <img> without fetching text content', async () => {
    const contentTextFetches: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-img',
              title: 'Costco Receipt Photo',
              filename: 'receipt.png',
              file_ext: '.png',
              mime_type: 'image/png',
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/content')) {
        contentTextFetches.push(url);
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-img" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      const img = (await screen.findByTestId('image-preview-img')) as HTMLImageElement;
      expect(img.getAttribute('src')).toBe('/api/v1/documents/doc-img/content');
      expect(img.getAttribute('alt')).toBe('Costco Receipt Photo');
      expect(contentTextFetches).toHaveLength(0);
    } finally {
      qc.clear();
    }
  });

  it('shows extracted text banner for binary Office (.xlsx) without fetching raw ZIP bytes', async () => {
    const contentTextFetches: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-xlsx',
              title: '2026 Budget Workbook',
              filename: 'budget.xlsx',
              file_ext: '.xlsx',
              mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
              chunks: [
                {
                  chunk_index: 0,
                  source_type: 'document_text',
                  section_label: 'Sheet 1',
                  content: 'Category\tMonthly\nGroceries\t1200',
                },
              ],
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/content')) {
        contentTextFetches.push(url);
        return new Response('PK\x03\x04BINARY', { status: 200 });
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-xlsx" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      const pre = await screen.findByTestId('binary-fallback-pre');
      expect(screen.getByText(/Showing extracted text preview/i)).toBeInTheDocument();
      expect(pre).toHaveTextContent('Groceries');
      expect(pre.textContent).not.toContain('PK');
      expect(contentTextFetches).toHaveLength(0);
    } finally {
      qc.clear();
    }
  });

  it('pretty-prints JSON, parses UTF-8 BOM TSV as a table, and sandboxes HTML iframes', async () => {
    let activeMode: 'json' | 'tsv' | 'html' = 'json';
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        if (activeMode === 'json') {
          return new Response(
            JSON.stringify(
              makePreviewDoc({
                id: 'doc-json',
                title: 'Portfolio Export',
                filename: 'portfolio.json',
                file_ext: '.json',
                mime_type: 'application/json',
              }),
            ),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        if (activeMode === 'tsv') {
          return new Response(
            JSON.stringify(
              makePreviewDoc({
                id: 'doc-tsv',
                title: 'Holdings TSV',
                filename: 'holdings.tsv',
                file_ext: '.tsv',
                mime_type: 'text/tab-separated-values',
              }),
            ),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-html',
              title: 'Statement HTML',
              filename: 'statement.html',
              file_ext: '.html',
              mime_type: 'text/html',
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/content')) {
        if (activeMode === 'json') {
          return new Response('{"account":"Checking","balance":1250}', { status: 200 });
        }
        if (activeMode === 'tsv') {
          return new Response('\uFEFFSymbol\tShares\nVTI\t120\nVXUS\t85', { status: 200 });
        }
        return new Response('<h1>Synthetic Statement</h1>', { status: 200 });
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { rerender } = render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-json" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      const jsonPre = await screen.findByTestId('json-preview-pre');
      await waitFor(() => {
        expect(jsonPre.textContent).toContain('"account": "Checking"');
      });

      activeMode = 'tsv';
      rerender(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-tsv" onClose={vi.fn()} />
        </QueryClientProvider>,
      );
      const tsvTable = await screen.findByTestId('csv-preview-table');
      expect(tsvTable).toHaveTextContent('Symbol');
      expect(tsvTable).toHaveTextContent('VTI');
      expect(tsvTable).toHaveTextContent('120');

      activeMode = 'html';
      rerender(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-html" onClose={vi.fn()} />
        </QueryClientProvider>,
      );
      const htmlFrame = (await screen.findByTestId('html-preview-iframe')) as HTMLIFrameElement;
      expect(htmlFrame.getAttribute('sandbox')).toBe('');
      await waitFor(() => {
        expect(htmlFrame.getAttribute('srcdoc')).toContain('Synthetic Statement');
      });
    } finally {
      qc.clear();
    }
  });

  it('renders PDF preview via /pages/1 <img> (no <iframe>), supports Prev/Next paging, and falls back to extracted text on error', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-pdf',
              title: '2025 Synthetic Return',
              filename: 'return.pdf',
              file_ext: '.pdf',
              mime_type: 'application/pdf',
              page_count: 3,
              chunks: [
                {
                  chunk_index: 0,
                  source_type: 'document_text',
                  section_label: 'Form 1040',
                  content: 'Form 1040 AGI $421,500 fallback text.',
                },
              ],
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-pdf" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      const img = (await screen.findByTestId('pdf-page-preview-img')) as HTMLImageElement;
      expect(container.querySelector('iframe')).toBeNull();
      expect(img.getAttribute('src')).toBe('/api/v1/documents/doc-pdf/pages/1');
      expect(screen.getByTestId('pdf-page-indicator')).toHaveTextContent('Page 1 of 3');

      fireEvent.click(screen.getByTestId('pdf-next-page-btn'));
      expect(img.getAttribute('src')).toBe('/api/v1/documents/doc-pdf/pages/2');
      expect(screen.getByTestId('pdf-page-indicator')).toHaveTextContent('Page 2 of 3');

      fireEvent.click(screen.getByTestId('pdf-prev-page-btn'));
      expect(img.getAttribute('src')).toBe('/api/v1/documents/doc-pdf/pages/1');

      fireEvent.error(img);
      const fallback = await screen.findByTestId('pdf-fallback-pre');
      expect(fallback).toHaveTextContent('Form 1040 AGI $421,500 fallback text.');
    } finally {
      qc.clear();
    }
  });

  it('renders Excel-native modal with banners, formula bar on cell click, column sorting, and Copy CSV', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-xlsx-native',
              title: 'Holdings Workbook',
              filename: 'holdings.xlsx',
              file_ext: '.xlsx',
              mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
              sheets: [
                {
                  name: 'Holdings',
                  banners: ['Schwab Joint · 2026'],
                  rows: [
                    ['Symbol', 'Value'],
                    ['VXUS', '$70,400'],
                    ['VTI', '$251,600'],
                  ],
                  total_rows: 3,
                  col_count: 2,
                },
              ],
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-xlsx-native" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('excel-modal-banners')).toHaveTextContent('Schwab Joint · 2026');
      expect(screen.getByTestId('excel-formula-bar')).toHaveTextContent('A1');

      fireEvent.click(screen.getByText('$70,400'));
      expect(screen.getByTestId('excel-formula-bar')).toHaveTextContent('B2');
      expect(screen.getByTestId('excel-formula-bar')).toHaveTextContent('$70,400');

      fireEvent.click(screen.getByTestId('excel-sort-col-1'));
      expect(screen.getByTestId('excel-sort-col-1')).toHaveTextContent('↑');
      expect(screen.getByTestId('copy-csv-btn')).toBeInTheDocument();
    } finally {
      qc.clear();
    }
  });

  it('intercepts Download and Open PDF using authenticated fetch with credentials: include and Blob URL', async () => {
    const fetchCalls: Array<{ url: string; credentials?: RequestCredentials | undefined }> = [];
    const createObjectURLSpy = vi.fn().mockReturnValue('blob:https://fin.local/test-pdf');
    const revokeObjectURLSpy = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', {
      value: createObjectURLSpy,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, 'revokeObjectURL', {
      value: revokeObjectURLSpy,
      configurable: true,
      writable: true,
    });
    const openSpy = vi.spyOn(window, 'open').mockReturnValue({} as Window);

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      fetchCalls.push({ url, credentials: init?.credentials });
      if (url.endsWith('/preview')) {
        return new Response(
          JSON.stringify(
            makePreviewDoc({
              id: 'doc-auth-pdf',
              title: 'Tax Return',
              filename: 'tax.pdf',
              file_ext: '.pdf',
              mime_type: 'application/pdf',
              page_count: 2,
            }),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.endsWith('/content')) {
        return new Response(new Blob(['%PDF-1.4'], { type: 'application/pdf' }), {
          status: 200,
          headers: { 'Content-Type': 'application/pdf' },
        });
      }
      return new Response('', { status: 200 });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      render(
        <QueryClientProvider client={qc}>
          <DocumentPreviewModal documentId="doc-auth-pdf" onClose={vi.fn()} />
        </QueryClientProvider>,
      );

      const dlBtn = await screen.findByTestId('preview-download-btn');
      fireEvent.click(dlBtn);
      await waitFor(() => {
        expect(
          fetchCalls.some((c) => c.url.endsWith('/api/v1/documents/doc-auth-pdf/content') && c.credentials === 'include'),
        ).toBe(true);
      });
      expect(createObjectURLSpy).toHaveBeenCalled();

      const openPdfBtn = await screen.findByTestId('preview-open-pdf-btn');
      fireEvent.click(openPdfBtn);
      await waitFor(() => {
        expect(openSpy).toHaveBeenCalledWith(
          'blob:https://fin.local/test-pdf',
          '_blank',
          'noopener,noreferrer',
        );
      });
    } finally {
      qc.clear();
    }
  });
});
