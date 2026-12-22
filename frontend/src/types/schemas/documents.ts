import { z } from 'zod';
import { ViewScopeSchema } from './common';

export const DocumentCategorySchema = z.enum([
  'paystubs_w2',
  'tax_returns',
  'bank_credit_statements',
  'portfolio_statements',
  'insurance_benefits',
  'other',
]);
export type DocumentCategory = z.infer<typeof DocumentCategorySchema>;

export const DirectiveTagSchema = z.enum([
  'general',
  'tax_hint',
  'cashflow_hint',
  'forecast_hint',
  'ignore_item',
]);
export type DirectiveTag = z.infer<typeof DirectiveTagSchema>;

export const DocumentNoteDTOSchema = z.object({
  id: z.string(),
  document_id: z.string(),
  author_user_id: z.string(),
  author_display_name: z.string().optional(),
  note_text: z.string(),
  directive_tag: DirectiveTagSchema,
  created_at: z.string(),
  updated_at: z.string(),
});
export type DocumentNoteDTO = z.infer<typeof DocumentNoteDTOSchema>;

export const VaultDocumentDTOSchema = z.object({
  id: z.string(),
  household_id: z.string(),
  owner_user_id: z.string(),
  owner_display_name: z.string().optional(),
  series_key: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string(),
  version_number: z.number().int(),
  filename: z.string(),
  file_ext: z.string(),
  sha256: z.string(),
  byte_size: z.number().int(),
  visibility: z.enum(['household', 'private']),
  structured_summary: z.record(z.string(), z.unknown()).nullable().optional(),
  raw_text_char_count: z.number().int().default(0),
  notes_count: z.number().int().default(0),
  notes: z.array(DocumentNoteDTOSchema).default([]),
  routed_targets: z.array(z.string()).default([]),
  pending_clarifications: z.array(z.string()).default([]),
  has_raw_file: z.boolean().optional(),
  folder_id: z.string().nullable().optional(),
  preview_snippet: z.string().nullable().optional(),
  preview_banner: z.string().nullable().optional(),
  preview_rows: z.array(z.array(z.string())).nullable().optional(),
  preview_thumbnail_data_url: z.string().nullable().optional(),
  duplicate: z.boolean().optional(),
  skipped: z.boolean().optional(),
  duplicate_reason: z.string().nullable().optional(),
  created_at: z.string(),
});
export type VaultDocumentDTO = z.infer<typeof VaultDocumentDTOSchema>;

export const VaultFolderDTOSchema = z
  .object({
    id: z.string(),
    name: z.string(),
    parent_id: z.string().nullable().optional(),
    color: z.string().nullable().optional(),
    visibility: z.enum(['household', 'private']).optional(),
    doc_count: z.number().int().optional(),
    subfolder_count: z.number().int().optional(),
    created_at: z.string().optional(),
    updated_at: z.string().optional(),
  })
  .passthrough();
export type VaultFolderDTO = z.infer<typeof VaultFolderDTOSchema>;

export const VaultFoldersListResponseSchema = z
  .object({
    scope: ViewScopeSchema.optional(),
    folders: z.array(VaultFolderDTOSchema).default([]),
  })
  .passthrough();
export type VaultFoldersListResponse = z.infer<typeof VaultFoldersListResponseSchema>;

export const DocumentsListResponseSchema = z.object({
  scope: ViewScopeSchema,
  documents: z.array(VaultDocumentDTOSchema),
});

export const DocumentCitationDTOSchema = z.object({
  document_id: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string(),
  version_number: z.number().int(),
  section_label: z.string(),
  citation_label: z.string().nullable().optional(),
  page_start: z.number().int().nullable().optional(),
  snippet: z.string(),
  score: z.number(),
  is_user_note: z.boolean(),
});
export const DocumentCitationSchema = DocumentCitationDTOSchema;
export type DocumentCitationDTO = z.infer<typeof DocumentCitationDTOSchema>;

export const DocumentAskResponseSchema = z.object({
  query: z.string(),
  scope: ViewScopeSchema,
  answer: z.string(),
  citations: z.array(DocumentCitationDTOSchema),
});
export type DocumentAskResponse = z.infer<typeof DocumentAskResponseSchema>;

export const BatchDocumentUploadResultSchema = z.object({
  filename: z.string(),
  status: z.enum(['uploaded', 'duplicate', 'error']),
  duplicate_reason: z.string().nullable().optional(),
  detected_category: DocumentCategorySchema.nullable().optional(),
  document: VaultDocumentDTOSchema.nullable().optional(),
  error: z.string().nullable().optional(),
});

export const BatchDocumentUploadResponseSchema = z.object({
  total: z.number().int(),
  succeeded: z.number().int(),
  skipped_duplicates: z.number().int().optional(),
  failed: z.number().int(),
  results: z.array(BatchDocumentUploadResultSchema),
});
export type BatchDocumentUploadResponse = z.infer<typeof BatchDocumentUploadResponseSchema>;

export const XlsxSheetPreviewSchema = z.object({
  name: z.string(),
  rows: z.array(z.array(z.string())),
  total_rows: z.number().int(),
  col_count: z.number().int(),
  banners: z.array(z.string()).optional(),
});
export type XlsxSheetPreview = z.infer<typeof XlsxSheetPreviewSchema>;

export const DocumentPreviewResponseSchema = z.object({
  id: z.string(),
  title: z.string(),
  category: DocumentCategorySchema,
  document_date: z.string().nullable().optional(),
  version_number: z.number().int(),
  filename: z.string(),
  file_ext: z.string(),
  byte_size: z.number().int(),
  visibility: z.enum(['household', 'private']),
  has_raw_file: z.boolean(),
  page_count: z.number().int().nullable().optional(),
  mime_type: z.string().nullable().optional(),
  structured_summary: z.record(z.string(), z.unknown()).nullable().optional(),
  sheets: z.array(XlsxSheetPreviewSchema).optional(),
  notes: z.array(DocumentNoteDTOSchema).default([]),
  chunks: z
    .array(
      z.object({
        chunk_index: z.number().int(),
        source_type: z.string(),
        section_label: z.string(),
        content: z.string(),
      }),
    )
    .default([]),
});
export type DocumentPreviewResponse = z.infer<typeof DocumentPreviewResponseSchema>;

export const ReanalyzeDocumentResultSchema = z.object({
  document_id: z.string(),
  title: z.string(),
  category: z.string(),
  routed_targets: z.array(z.string()).default([]),
  pending_clarifications: z.array(z.string()).default([]),
  status: z.enum(['ok', 'error']),
  error: z.string().nullable().optional(),
});

export const ReanalyzeDocumentsResponseSchema = z.object({
  scanned: z.number().int(),
  updated: z.number().int(),
  routed_counts: z.object({
    tax: z.number().int().default(0),
    cashflow: z.number().int().default(0),
    portfolio: z.number().int().default(0),
    transactions: z.number().int().default(0),
    forecast: z.number().int().default(0),
  }),
  results: z.array(ReanalyzeDocumentResultSchema).default([]),
});
export type ReanalyzeDocumentsResponse = z.infer<typeof ReanalyzeDocumentsResponseSchema>;

export const VaultInsightItemSchema = z.object({
  id: z.string(),
  severity: z.enum(['info', 'warn']),
  title: z.string(),
  detail: z.string(),
  action_label: z.string(),
  action_kind: z.enum(['ask_advisor', 'upload', 'open_document']),
  document_id: z.string().nullable().optional(),
  advisor_prompt: z.string().nullable().optional(),
});
export type VaultInsightItem = z.infer<typeof VaultInsightItemSchema>;

export const VaultInsightsResponseSchema = z.object({
  summary: z.object({
    total_docs: z.number().int(),
    by_category: z.record(z.string(), z.number().int()),
    ocr_count: z.number().int(),
    unrouted_count: z.number().int(),
  }),
  insights: z.array(VaultInsightItemSchema),
});
export type VaultInsightsResponse = z.infer<typeof VaultInsightsResponseSchema>;
