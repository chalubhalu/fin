import { z } from 'zod';
import { ReanalyzeDocumentsResponseSchema } from './documents';

export const ConnectorCatalogItemSchema = z.object({
  institution_id: z.string(),
  display_name: z.string(),
  monogram_key: z.string(),
  supported_modes: z.array(z.string()).optional(),
  tier_a_modes: z.array(z.string()).optional(),
  tier_b_modes: z.array(z.string()).optional(),
  tier_c_modes: z.array(z.string()).optional(),
  allowed_domains: z.array(z.string()).optional(),
  export_instructions: z.string(),
});
export type ConnectorCatalogItem = z.infer<typeof ConnectorCatalogItemSchema>;

export const ConnectorCatalogResponseSchema = z.object({
  institutions: z.array(ConnectorCatalogItemSchema),
});

export const ConnectionStatusSchema = z.enum([
  'healthy',
  'syncing',
  'needs_reauth',
  'rate_limited',
  'circuit_open',
  'error',
  'paused',
  'archived',
]);
export type ConnectionStatus = z.infer<typeof ConnectionStatusSchema>;

export const ConnectionDTOSchema = z.object({
  id: z.string(),
  institution_id: z.string(),
  connector_type: z.string(),
  display_name: z.string(),
  logo_data_url: z.string().nullable().optional(),
  status: ConnectionStatusSchema,
  status_message: z.string().nullable().optional(),
  last_synced_at: z.string().nullable(),
  consent_expires_at: z.string().nullable().optional(),
  account_count: z.number().int(),
});
export type ConnectionDTO = z.infer<typeof ConnectionDTOSchema>;

export const ConnectionsListResponseSchema = z.object({
  connections: z.array(ConnectionDTOSchema),
});

export const ConnectionCreateResponseSchema = z.object({
  connection: ConnectionDTOSchema,
});

export const SyncRunResponseSchema = z.object({
  sync_run_id: z.string(),
  status: z.string(),
  accounts_updated: z.number().int(),
  txns_added: z.number().int(),
  quarantined_txns: z.number().int(),
});
export type SyncRunResponse = z.infer<typeof SyncRunResponseSchema>;

export const ImportPresetSchema = z.object({
  preset_id: z.string(),
  institution_id: z.string().nullable().optional(),
  display_name: z.string(),
  format: z.string().optional(),
  instructions: z.string().optional(),
});
export type ImportPreset = z.infer<typeof ImportPresetSchema>;

export const ImportPresetsResponseSchema = z.object({
  presets: z.array(ImportPresetSchema),
});

export const ImportPreviewRowSchema = z.object({
  posted_date: z.string(),
  description: z.string(),
  amount_minor: z.number().int(),
  is_duplicate: z.boolean(),
  is_transfer_candidate: z.boolean().optional(),
});

export const ImportPreviewResponseSchema = z.object({
  preview_token: z.string(),
  new_count: z.number().int(),
  duplicate_count: z.number().int(),
  transfer_candidate_count: z.number().int(),
  warnings: z.array(z.string()),
  sample_rows: z.array(ImportPreviewRowSchema),
});
export type ImportPreviewResponse = z.infer<typeof ImportPreviewResponseSchema>;

export const ImportCommitResponseSchema = z.object({
  batch_id: z.string(),
  inserted_count: z.number().int(),
  skipped_duplicate_count: z.number().int(),
});
export type ImportCommitResponse = z.infer<typeof ImportCommitResponseSchema>;

export const StatementKindSchema = z.enum(['bank', 'credit_card', 'portfolio']);
export type StatementKind = z.infer<typeof StatementKindSchema>;

export const StatementPreviewTransactionSchema = z.object({
  posted_date: z.string(),
  description: z.string(),
  amount_minor: z.number().int(),
  suggested_category: z.string().nullable().optional(),
  is_duplicate: z.boolean().default(false),
});

export const StatementPreviewHoldingSchema = z.object({
  symbol: z.string(),
  name: z.string().nullable().optional(),
  quantity_decimal: z.string(),
  unit_price_decimal: z.string().nullable().optional(),
  market_value_minor: z.number().int(),
  cost_basis_minor: z.number().int().nullable().optional(),
});

export const StatementDiagnosticsSchema = z.object({
  parser: z.string(),
  page_count: z.number().int().default(1),
  raw_line_count: z.number().int().default(0),
  extracted_tx_count: z.number().int().default(0),
  extracted_holding_count: z.number().int().default(0),
  warnings: z.array(z.string()).default([]),
});

export const StatementScanPreviewResponseSchema = z.object({
  preview_token: z.string(),
  filename: z.string(),
  statement_kind: StatementKindSchema,
  detected_institution: z.string().nullable().optional(),
  statement_date: z.string().nullable().optional(),
  ending_balance_minor: z.number().int().nullable().optional(),
  transactions: z.array(StatementPreviewTransactionSchema).default([]),
  holdings: z.array(StatementPreviewHoldingSchema).default([]),
  net_contributions_minor: z.number().int().default(0),
  diagnostics: StatementDiagnosticsSchema,
});
export type StatementScanPreviewResponse = z.infer<typeof StatementScanPreviewResponseSchema>;

export const StatementCommitResponseSchema = z.object({
  account_id: z.string(),
  inserted_txns: z.number().int(),
  skipped_duplicates: z.number().int(),
  updated_holdings: z.number().int(),
  ending_balance_minor: z.number().int().nullable().optional(),
});
export type StatementCommitResponse = z.infer<typeof StatementCommitResponseSchema>;

export const InboxConfigSchema = z.object({
  enabled: z.boolean(),
  watch_dir: z.string(),
  last_scanned_at: z.string().nullable().optional(),
});
export type InboxConfig = z.infer<typeof InboxConfigSchema>;

export const InboxPendingItemSchema = z.object({
  id: z.string(),
  filename: z.string(),
  file_sha256: z.string(),
  statement_kind: z.string(),
  detected_institution: z.string().nullable().optional(),
  extracted_tx_count: z.number().int(),
  extracted_holding_count: z.number().int(),
  ending_balance_minor: z.number().int().nullable().optional(),
  preview_token: z.string(),
  scanned_at: z.string(),
});
export type InboxPendingItem = z.infer<typeof InboxPendingItemSchema>;

export const InboxPendingResponseSchema = z.object({
  items: z.array(InboxPendingItemSchema),
});

export const CreateAndLinkAccountResponseSchema = z.object({
  account: z.object({
    id: z.string(),
    name: z.string(),
    account_class: z.string(),
    institution_id: z.string(),
    mask_last4: z.string().nullable().optional(),
  }),
  reanalyze: ReanalyzeDocumentsResponseSchema,
});
export type CreateAndLinkAccountResponse = z.infer<typeof CreateAndLinkAccountResponseSchema>;

export const PlaidConfigSchema = z.object({
  configured: z.boolean(),
  env: z.enum(['sandbox', 'production']).default('sandbox'),
  client_id_masked: z.string().nullable().optional(),
  owner_display_name: z.string().nullable().optional(),
  has_sandbox_secret: z.boolean().optional(),
  has_production_secret: z.boolean().optional(),
  item_count: z.number().int().default(0),
  max_trial_items: z.number().int().default(10),
});
export type PlaidConfig = z.infer<typeof PlaidConfigSchema>;

export const PlaidLinkTokenResponseSchema = z.object({
  link_token: z.string(),
  expiration: z.string().nullable().optional(),
  env: z.enum(['sandbox', 'production']).optional(),
});
export type PlaidLinkTokenResponse = z.infer<typeof PlaidLinkTokenResponseSchema>;

export const PlaidDiscoveredAccountSchema = z.object({
  plaid_account_id: z.string(),
  name: z.string(),
  official_name: z.string().nullable().optional(),
  mask_last4: z.string().nullable().optional(),
  account_class: z.string(),
  subtype: z.string().nullable().optional(),
  balance_minor: z.number().int(),
  currency: z.string().default('USD'),
  suggested_existing_account_id: z.string().nullable().optional(),
  suggested_existing_account_name: z.string().nullable().optional(),
});
export type PlaidDiscoveredAccount = z.infer<typeof PlaidDiscoveredAccountSchema>;

export const PlaidExchangeResponseSchema = z.object({
  connection: ConnectionDTOSchema,
  discovered_accounts: z.array(PlaidDiscoveredAccountSchema),
});
export type PlaidExchangeResponse = z.infer<typeof PlaidExchangeResponseSchema>;

export const PlaidFinalizeResponseSchema = z.object({
  linked_count: z.number().int(),
  created_count: z.number().int(),
  sync_result: SyncRunResponseSchema.optional(),
});
export type PlaidFinalizeResponse = z.infer<typeof PlaidFinalizeResponseSchema>;
