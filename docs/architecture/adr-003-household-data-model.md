# ADR-003: Multi-User & Couple Household Data Model

- **Status:** Proposed v2 — Gate 2 Revision (Updated per User `#70`: Default `household` Visibility & Exclude Joint Accounts from Individual Views)
- **Date:** 2026-11-25
- **Owner:** Tech Lead (`tech-lead`)
- **Reviewers:** `@sec-eng`, `@backend`, `@ux`, `@qa`, `@director`

---

## Context

Fin serves both an **individual** user and a **couple / household** (inspired by Monarch Money's household collaboration). Couples need:
1. A unified **Combined Household** view of Net Worth, Portfolio, and Monthly Cashflow.
2. Separate **Mine** and **Partner** lenses without double-counting shared/joint accounts.
3. True **privacy isolation** for accounts marked `private` (e.g., personal discretionary credit card, individual gifts, or pre-marital account a partner chooses not to share yet).
4. Protection against **joint-account double-counting** when both partners connect their own logins to the same joint bank/brokerage account (e.g., joint Chase checking or joint SFCU account).
5. Clean **internal transfer netting** across partners' accounts (e.g., Partner A transfers rent money to Joint Checking, or Joint Checking pays Partner B's credit card).

---

## Decision

### 1. Core Domain Model

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ USERS : "has members"
    HOUSEHOLDS ||--o{ INSTITUTION_CONNECTIONS : "contains"
    USERS ||--o{ INSTITUTION_CONNECTIONS : "owns connection"
    HOUSEHOLDS ||--o{ ACCOUNTS : "tracks"
    INSTITUTION_CONNECTIONS ||--o{ ACCOUNTS : "syncs"
    ACCOUNTS ||--o{ ACCOUNT_OWNERS : "owned by"
    USERS ||--o{ ACCOUNT_OWNERS : "owns"
    ACCOUNTS ||--o{ HOLDINGS : "holds"
    SECURITIES ||--o{ HOLDINGS : "referenced by"
    SECURITIES ||--o{ SECURITY_PRICES : "priced by"
    ACCOUNTS ||--o{ TAX_LOTS : "tracks lots"
    ACCOUNTS ||--o{ TRANSACTIONS : "records"
    ACCOUNTS ||--o{ BALANCE_SNAPSHOTS : "daily history"
    INSTITUTION_CONNECTIONS ||--o{ SYNC_RUNS : "logs"
    USERS ||--o{ AUDIT_LOGS : "audited actions"
```

### 2. Ownership, Visibility & Joint-Account Semantics

Every `account` carries two orthogonal attributes:
1. **`ownership_scope`**: `'individual'` | `'shared'`
   - `individual`: Owned by 1 user in `account_owners` (`split_bps = 10000`).
   - `shared`: Jointly owned by 2+ household members in `account_owners` (default 50/50 -> `split_bps = 5000` each, customizable, invariant `SUM(split_bps) = 10000` across owners).
2. **`visibility`**: `'private'` | `'household'` (**Defaults to `'household'` (Shared by default) per User `#70`**, with a 1-click per-account opt-out to `'private'`)
   - `private`: Strictly visible ONLY to `owner_user_id` with full `SEC-24`–`SEC-26` SQL/IDOR/SSE isolation (enforced: `shared` accounts MUST have `visibility = 'household'`; only `individual` accounts may be `private`).
   - `household`: Visible to all authenticated members of the same `household_id`.

### 3. View Lens & Anti-Double-Counting Mathematical Invariants

For an authenticated viewer `V` in household `H`:

| View Lens (`scope`) | Included Accounts | Calculation Rule | Private Partner Accounts |
|---|---|---|---|
| **`household` (Combined)** | All active, non-suppressed accounts in `H` where `visibility = 'household'` (plus viewer's own `private` accounts when viewing own combined rollup — NEVER partner's private accounts) | **100% of each distinct `account_id` counted ONCE** (includes all `individual` household-visible + all `shared`/joint accounts) | Excluded (never exposed or inferred) |
| **`mine`** | Viewer `V`'s `individual` accounts ONLY (both `private` and `household`) | **Joint (`shared`) accounts are EXCLUDED (ignored)** per User `#70` — `Mine` shows 100% of `V`'s individual accounts only | Excluded |
| **`partner`** | Partner `P`'s `individual` accounts with `visibility = 'household'` ONLY | **Joint (`shared`) accounts are EXCLUDED (ignored)** per User `#70` — `Partner` shows 100% of `P`'s household-visible individual accounts only | **Strictly Excluded** |

**Critical Invariant**: `Combined Household Net Worth` is ALWAYS computed over `SELECT DISTINCT account_id` (never summing joined rows of `account_owners`) and MUST exclude any account with `merged_into_account_id IS NOT NULL`.

### 4. Duplicate Joint Account Suppression (`merged_into_account_id`)
When Partner A and Partner B both link their own Chase or Stanford FCU logins, both connections may return the same joint checking account:
1. **Strict Privacy Gate on Detection**: Duplicate joint account detection MUST operate **strictly on pairs where BOTH accounts already have `visibility = 'household'`**. The detector MUST NEVER scan, match, or surface merge prompts against any `visibility = 'private'` account (preventing side-channel disclosure of a partner's private institution or last-4 digits).
2. Among mutually `household`-visible accounts across different `connection_id`s, the sync engine flags candidate duplicates matching `(household_id, institution_id, account_type, mask_last4)`.
3. Users confirm **"Merge as Joint Account"**:
   - One account becomes the canonical account (`ownership_scope = 'shared'`, both users added to `account_owners`).
   - The secondary feed's account record sets `merged_into_account_id = canonical.id` and `is_suppressed = TRUE`.
   - Suppressed accounts are excluded from ALL net worth, portfolio, and cashflow queries while retaining link provenance if the primary connection is later revoked.

### 5. Mandatory Repository-Level Authorization Enforcement (`SEC-23`–`SEC-26`)
- **Accounts, Holdings, Tax Lots, Transactions & Balance Snapshots**: Every query MUST pass through a typed `ViewerContext(user_id, household_id)` repository method injecting:
  ```sql
  WHERE a.household_id = :household_id
    AND a.is_suppressed = 0
    AND (a.visibility = 'household' OR a.owner_user_id = :viewer_user_id)
  ```
- **Strict Owner-Only Scope for `institution_connections` & `sync_runs` (`SEC-26`)**: Queries against `institution_connections` and `sync_runs` MUST be scoped strictly to:
  ```sql
  WHERE c.household_id = :household_id
    AND c.owner_user_id = :viewer_user_id
  ```
  (NEVER `OR visibility = 'household'`). A partner viewing a shared/`household`-visible account sees ONLY sanitized account-level `sync_health` and `last_synced_at` — never the other partner's connection records, error traces, or sync-run logs.
- **Per-User SSE Stream Filtering**: `GET /api/v1/events/sync-stream` MUST filter every outbound SSE event by the connected session's `ViewerContext` so Partner A's `private` account sync progress, connection alerts, or MFA re-auth notifications are NEVER emitted to Partner B's stream.
- **Uniform `404` on Cross-User IDOR (`SEC-24`)**: Accessing a non-existent resource or a partner's `private` resource (or another user's `institution_connection`/`sync_run`) by ID returns a uniform `404 Not Found` (preventing existence probing). Unauthorized mutations on a partner's `household`-visible resource return `403 Forbidden`.
- **No Side-Channel Leakage (`SEC-25`)**: Aggregate endpoints (`/api/v1/net-worth`, `/api/v1/cashflow`, `/api/v1/portfolio`) MUST NEVER include Partner B's `private` accounts in totals shown to Partner A (preventing Partner A from computing `Household Total - Visible Accounts = Partner Private Balance`).
- **Owner-Only Visibility & Connection Control (`SEC-26`)**: Only the `owner_user_id` of an `individual` account can toggle its `visibility` between `private` and `household` or re-link/delete its `institution_connection`. All visibility changes, unlocks, and connection events are written to the append-only `audit_logs` table (`SEC-12`, `SEC-22`).

### 6. Internal Transfer Netting
- Transfers between any two accounts visible in the active scope (`transfer_pair_tx_id` linking debit `-X` and credit `+X` within a configurable date window, e.g., `<= 4–5 days`) are marked `is_internal_transfer = TRUE` and excluded from Income and Expense cashflow totals.
- **Zero Private-Account Leakage in `TransferMatcher`**: `TransferMatcher` MUST NEVER cross-correlate against a partner's `private` account on behalf of another user or emit a `private` account's ID, name, or balance in any partner's transaction API DTO (`transfer_pair_tx_id` and linked account metadata are redacted to `null` if the counterparty account is not authorized under the viewer's `ViewerContext`).

---

## Key Schema Conventions

- **Primary Keys**: UUIDv7 (time-ordered, non-guessable, safe against enumeration IDORs).
- **Timestamps**: UTC ISO-8601 (`TEXT` in SQLCipher, `datetime` with `timezone.utc` in Python).
- **Money**: `*_minor INTEGER NOT NULL` (`BIGINT` minor units) + `currency TEXT NOT NULL DEFAULT 'USD'`.
- **Shares/Prices**: `*_decimal TEXT NOT NULL` (canonical `Decimal` string).
- **Soft Deletes / Auditability**: Accounts and connections support archival (`is_active = 0`) so historical net worth charts remain accurate when a credit card or brokerage account is closed.

---

## Consequences

### Positive
- Prevents both common couple-finance bugs: double-counting joint accounts and leaking partner private balances via aggregate totals.
- Works seamlessly for a single user in `v0.1–v0.3` (1 household, 1 user) and activates full Couple Mode in `v0.4` with zero schema rewrite!

### Negative / Mitigations
- **Split-view semantics can confuse users if unlabeled**: Mitigated by explicit UX design (`docs/ux/user-journeys.md`) clearly separating Individual vs. Shared buckets in Mine/Partner views while always showing exact deduplicated totals in Combined Household view.
