import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { VaultDocumentCard } from '../features/documents/VaultDocumentCard';
import { handleDemoApiRequest } from '../lib/demo-api';
import type { VaultDocumentDTO } from '../types/api';

function makeDoc(overrides: Partial<VaultDocumentDTO> = {}): VaultDocumentDTO {
  return {
    id: 'doc-pdf-1',
    household_id: 'hh-1',
    owner_user_id: 'u-1',
    series_key: 'series-1',
    title: '2025 Synthetic Tax Packet',
    category: 'tax_returns',
    document_date: '2026-04-08',
    version_number: 1,
    filename: 'tax-2025.pdf',
    file_ext: '.pdf',
    sha256: 'abc123',
    byte_size: 204_800,
    visibility: 'household',
    raw_text_char_count: 1500,
    notes_count: 0,
    notes: [],
    routed_targets: [],
    pending_clarifications: [],
    has_raw_file: true,
    created_at: '2026-04-08T12:00:00Z',
    ...overrides,
  };
}

function renderCard(doc: VaultDocumentDTO) {
  return render(
    <VaultDocumentCard
      seriesKey={doc.series_key}
      latest={doc}
      versions={[doc]}
      currentUserId="u-1"
      isHighlighted={false}
      householdAccounts={[]}
      onPreview={vi.fn()}
      onRename={vi.fn()}
      renamePending={false}
      onDelete={vi.fn()}
      onReanalyze={vi.fn()}
      reanalyzePending={false}
      onAddNote={vi.fn()}
      addNotePending={false}
      onDeleteNote={vi.fn()}
      onCreateAndLink={vi.fn()}
      createAndLinkPending={false}
      createAndLinkDocId={undefined}
      onLinkAccount={vi.fn()}
      linkAccountPending={false}
    />,
  );
}

describe('v3.20.0 Vault Previews', () => {
  it('VaultDocumentCard renders /thumbnail <img> for PDF with zero <iframe> and falls back to excerpt on error', () => {
    const doc = makeDoc({
      preview_snippet: 'Form 1040 AGI $421,500 synthetic excerpt.',
    });
    const { container } = renderCard(doc);

    expect(container.querySelector('iframe')).toBeNull();
    const img = screen.getByRole('img', { name: doc.title }) as HTMLImageElement;
    expect(img.getAttribute('src')).toBe('/api/v1/documents/doc-pdf-1/thumbnail');

    fireEvent.error(img);
    expect(screen.getByText('Form 1040 AGI $421,500 synthetic excerpt.')).toBeInTheDocument();
  });

  it('VaultDocumentCard renders compact mini-table for XLSX preview_rows', () => {
    const doc = makeDoc({
      id: 'doc-xlsx-1',
      title: 'Holdings Workbook',
      filename: 'holdings.xlsx',
      file_ext: '.xlsx',
      preview_rows: [
        ['Symbol', 'Shares', 'Value'],
        ['VTI', '100', '$30,000'],
      ],
    });
    const { container } = renderCard(doc);

    expect(container.querySelector('iframe')).toBeNull();
    expect(screen.getByText('Symbol')).toBeInTheDocument();
    expect(screen.getByText('VTI')).toBeInTheDocument();
    expect(screen.getByText('$30,000')).toBeInTheDocument();
  });

  it('Demo Mode exposes v3.20.0 version and synthetic XLSX holdings preview', async () => {
    const dep = (await handleDemoApiRequest('/api/v1/system/deployment-status')) as {
      version: string;
    };
    expect(dep.version).toBe('3.20.0');

    const docs = (await handleDemoApiRequest('/api/v1/documents?scope=household')) as {
      documents: VaultDocumentDTO[];
    };
    const xlsx = docs.documents.find((d) => d.file_ext === '.xlsx');
    expect(xlsx).toBeDefined();
    expect(xlsx?.preview_rows?.length).toBeGreaterThan(1);

    const preview = (await handleDemoApiRequest(
      '/api/v1/documents/demo-doc-holdings-xlsx/preview',
    )) as {
      sheets?: { name: string; rows: string[][] }[];
    };
    expect(preview.sheets?.[0]?.name).toBe('Holdings');
  });
});
