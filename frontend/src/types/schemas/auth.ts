import { z } from 'zod';

export const UserDTOSchema = z.object({
  id: z.string(),
  household_id: z.string(),
  email: z.string(),
  display_name: z.string(),
  role: z.string(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
});
export type UserDTO = z.infer<typeof UserDTOSchema>;

export const HouseholdDTOSchema = z.object({
  id: z.string(),
  name: z.string(),
  base_currency: z.string().default('USD'),
  default_filing_status: z.string().optional(),
  default_tax_state: z.string().optional(),
});
export type HouseholdDTO = z.infer<typeof HouseholdDTOSchema>;

export const AuthMeResponseSchema = z.object({
  user: UserDTOSchema,
  household: HouseholdDTOSchema,
  idle_timeout_seconds: z.number().int().optional(),
});
export type AuthMeResponse = z.infer<typeof AuthMeResponseSchema>;

export const VaultUserPickerItemSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  role: z.string(),
  avatar_color: z.string().nullable().optional(),
  has_passkeys: z.boolean().default(false),
});
export type VaultUserPickerItem = z.infer<typeof VaultUserPickerItemSchema>;

export const VaultUsersResponseSchema = z.object({
  users: z.array(VaultUserPickerItemSchema),
});

export const WebAuthnCredentialSchema = z.object({
  id: z.string(),
  device_name: z.string(),
  rp_id: z.string(),
  mode: z.enum(['prf', 'device_cookie']),
  created_at: z.string(),
  last_used_at: z.string().nullable().optional(),
});
export type WebAuthnCredential = z.infer<typeof WebAuthnCredentialSchema>;

export const WebAuthnCredentialsResponseSchema = z.object({
  credentials: z.array(WebAuthnCredentialSchema),
});
export type WebAuthnCredentialsResponse = z.infer<typeof WebAuthnCredentialsResponseSchema>;

export const WebAuthnRegisterOptionsResponseSchema = z.object({
  challenge_id: z.string(),
  options: z.record(z.string(), z.unknown()),
  prf_salt: z.string(),
});
export type WebAuthnRegisterOptionsResponse = z.infer<typeof WebAuthnRegisterOptionsResponseSchema>;

export const WebAuthnRegisterVerifyResponseSchema = z.object({
  credential: WebAuthnCredentialSchema,
});

export const WebAuthnLoginOptionsResponseSchema = z.object({
  challenge_id: z.string(),
  options: z.record(z.string(), z.unknown()),
  prf_salts: z.record(z.string(), z.string()),
});
export type WebAuthnLoginOptionsResponse = z.infer<typeof WebAuthnLoginOptionsResponseSchema>;

export const HouseholdMemberDTOSchema = z.object({
  id: z.string(),
  display_name: z.string(),
  email: z.string(),
  role: z.string(),
  birth_year: z.number().int().nullable().optional(),
  age: z.number().int().nullable().optional(),
  avatar_data_url: z.string().nullable().optional(),
  avatar_color: z.string().nullable().optional(),
  employment_status: z.string().nullable().optional(),
  employer_name: z.string().nullable().optional(),
  job_title: z.string().nullable().optional(),
  annual_compensation_minor: z.number().int().nullable().optional(),
  target_retirement_age: z.number().int().nullable().optional(),
  notes: z.string().nullable().optional(),
  created_at: z.string().optional(),
});
export type HouseholdMemberDTO = z.infer<typeof HouseholdMemberDTOSchema>;

export const HouseholdSummaryResponseSchema = z.object({
  household: HouseholdDTOSchema,
  active_user_id: z.string(),
  members: z.array(HouseholdMemberDTOSchema),
  policy: z.object({
    default_visibility: z.string(),
    joint_in_individual_views: z.string(),
  }),
});
export type HouseholdSummaryResponse = z.infer<typeof HouseholdSummaryResponseSchema>;

export const HouseholdTaxDefaultsPatchResponseSchema = z.object({
  household: HouseholdDTOSchema,
});
export type HouseholdTaxDefaultsPatchResponse = z.infer<
  typeof HouseholdTaxDefaultsPatchResponseSchema
>;

export const AddHouseholdMemberResponseSchema = z.object({
  member: HouseholdMemberDTOSchema,
});

export const DeploymentStatusResponseSchema = z.object({
  version: z.string(),
  deployment_mode: z.enum(['local', 'remote']),
  remote_proxy: z.enum(['none', 'tailscale_serve', 'cloudflare_access', 'render']),
  public_origin: z.string().nullable(),
  tls_active: z.boolean(),
  idle_timeout_seconds: z.number().int(),
});
export type DeploymentStatusResponse = z.infer<typeof DeploymentStatusResponseSchema>;

export const BackupVerifyResponseSchema = z.object({
  valid: z.boolean(),
  format_version: z.string(),
  created_at: z.string(),
  db_sha256: z.string(),
  db_size_bytes: z.number().int(),
});
export type BackupVerifyResponse = z.infer<typeof BackupVerifyResponseSchema>;

export const PartnerAgeSchema = z.object({
  user_id: z.string(),
  display_name: z.string(),
  birth_year: z.number().int().nullable(),
  age: z.number().int().nullable(),
});

export const DependentSchema = z.object({
  id: z.string().optional(),
  name: z.string(),
  birth_year: z.number().int(),
  age: z.number().int().optional(),
  relationship: z.string().default('child'),
});

export const DemographicsResponseSchema = z.object({
  household_id: z.string(),
  partner_ages: z.array(PartnerAgeSchema),
  dependents: z.array(DependentSchema),
});
export type DemographicsResponse = z.infer<typeof DemographicsResponseSchema>;
