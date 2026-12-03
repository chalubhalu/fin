import { z } from 'zod';

export const ViewScopeSchema = z.enum(['household', 'mine', 'partner']);
export type ViewScope = z.infer<typeof ViewScopeSchema>;

export const SyncHealthSchema = z.enum([
  'fresh',
  'aging',
  'syncing',
  'stale',
  'mfa_required',
  'error',
  'manual',
  'healthy',
]);
export type SyncHealth = z.infer<typeof SyncHealthSchema>;

export const HealthResponseSchema = z.object({
  status: z.string(),
  version: z.string(),
  vault_initialized: z.boolean(),
  vault_unlocked: z.boolean(),
  deployment_mode: z.string(),
});
export type HealthResponse = z.infer<typeof HealthResponseSchema>;

export const SharedOwnerSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
});

export const CurrencyBreakdownSchema = z.object({
  currency: z.string(),
  assets_minor: z.number().int(),
  liabilities_minor: z.number().int(),
  net_worth_minor: z.number().int(),
  account_count: z.number().int(),
});
