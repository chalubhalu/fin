import { z } from 'zod';

export const AdvisorMemorySchema = z
  .object({
    id: z.string(),
    category: z.string(),
    memory_key: z.string(),
    content: z.string(),
    confidence: z.number(),
    source_kind: z.string(),
    source_thread_id: z.string().nullable().optional(),
    is_pinned: z.boolean(),
    created_at: z.string(),
    updated_at: z.string(),
  })
  .passthrough();

export type AdvisorMemory = z.infer<typeof AdvisorMemorySchema>;

export const AdvisorMemoriesResponseSchema = z
  .object({
    memories: z.array(AdvisorMemorySchema),
  })
  .passthrough();

export type AdvisorMemoriesResponse = z.infer<typeof AdvisorMemoriesResponseSchema>;
