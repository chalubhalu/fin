# Backend Engineering Plan & Aggregator Feasibility Investigation

**Owner:** Backend Engineer (`@backend`)  
**Phase:** Phase 1 — Discovery, Architecture & Gate 1 Review  
**Status:** Proposed (Pending `@tech-lead`, `@sec-eng`, and `@director` Gate 1 Approval)  
**Target Workspace:** `backend/` (implementation begins only after Gate 1 approval)

---

## 1. Executive Summary & Key Aggregator Findings

A first-principles investigation of financial data aggregators in 2025–2026 reveals **one critical architectural trap** for self-hosted personal/couple finance apps: **leaning exclusively on Plaid as a solo/household developer will likely stall on OAuth compliance gates and item limits before all 8 priority institutions work.**

### Top 4 Findings

1. **Plaid Is Not Frictionless for Individual Self-Hosters (Major Pitfall):**
   - Plaid sunset its legacy 100-item free **Development** environment.
   - Legacy **Limited Production** (capped at 200 total API calls) **blocks US OAuth institutions** (Chase, Charles Schwab, Vanguard, Robinhood).
   - Plaid's newer **Trial Plan** (free, live data) caps usage at **10 lifetime Production Items** — tight for a **couple** spanning 8 priority institutions (which easily requires 10–16 Items across both partners). Scaling past Trial to Pay-As-You-Go Production (roughly $0.25–$0.50+/Item/month for Transactions plus per-Item/per-call fees for Investments/Balance) and clearing bank-specific OAuth queues (Chase, Schwab, Vanguard) routinely requires **business entity verification (LLC/EIN), a public corporate website/privacy policy, 1024×1024 branded assets, an MSA addendum, and 4–8+ week manual bank reviews** where hobbyist/personal apps are frequently rejected or stuck indefinitely "In Review."
   - **Decision:** Support Plaid as an **optional bring-your-own-keys connector**, NOT as a required dependency for v0.2.

2. **No Single Aggregator Covers All 8 Priority Institutions Cleanly:**
   - **Banking/Credit Cards (Chase, SFCU):** Best served by **SimpleFIN Bridge** ($1.50/month per partner, MX backend, zero LLC friction, 25 institutions) with **Teller.io** (free up to 100 live connections via mTLS) as a zero-cost Chase/credit-union alternative.
   - **Brokerage Holdings & Positions (Charles Schwab, Robinhood Brokerage/IRA, Vanguard):** Banking-centric aggregators (Teller) don't support investments, and SimpleFIN/MX has spotty holdings/cost-basis fidelity for Robinhood and Vanguard. **SnapTrade** (free for personal use / free Build tier up to 5 brokerage connections) and the **Charles Schwab Individual Developer API** (free for individual Schwab account holders) provide direct, reliable brokerage holdings & activity feeds.
   - **Niche Custodians & New Fintech Banking (`my529`, `HealthEquity HSA`, `Robinhood Banking` / `Robinhood Crypto`):**
     - **my529 (Utah 529):** Rarely/unreliably supported by any aggregator; **does not offer native OFX/QFX**; exports **CSV** from `my529.org`. Must treat CSV + manual snapshot as a **first-class primary workflow**.
     - **HealthEquity (HSA):** Notorious across Plaid, MX, and Finicity for aggressive MFA disconnect loops and portal bot walls. Attempt SimpleFIN/Plaid opportunistically, with **CSV import** as a hardened primary fallback.
     - **Robinhood Banking (Coastal Community Bank) & Robinhood Crypto:** Robinhood Banking (launched for Gold members via Coastal Community Bank) and Robinhood Crypto frequently diverge from core Robinhood brokerage feeds across aggregators. Design for separate sub-connector/import paths so cash, brokerage, and crypto never collide or silently drop.

3. **Decouple Share Quantities from Real-Time Market Prices:**
   - Aggregators rate-limit polling (SimpleFIN recommends ≤24 calls/day; Vanguard/Chase/HealthEquity lock accounts on aggressive polling).
   - To achieve **real-time portfolio & net worth tracking** safely, the backend will sync **account balances, transactions, and share quantities** on a gentle schedule (1–4×/day + user-triggered refresh with backoff) and compute **real-time portfolio valuation** locally by multiplying synced share/crypto quantities against a **dedicated Market Data Quote Service** (Schwab Market Data API / Yahoo Finance / Finnhub / CoinGecko).

4. **SFCU Confirmed = Stanford Federal Credit Union (Stanford FCU):**
   - Per user confirmation (`#20`), **SFCU** is locked as **Stanford Federal Credit Union (Stanford FCU)**. *(San Francisco Fire Credit Union is out of scope.)* Stanford FCU is supported via **SimpleFIN Bridge (MX)** and **Plaid**, with OFX/QFX & CSV export as a hardened fallback for credit-union MFA friction.

---

## 2. Aggregator Deep-Dive Comparison (Personal & Couple Self-Hosted Lens)

| Provider | Best For | Pricing (Personal/Couple) | Personal Dev Friction | Auth / Protocol | Investment Holdings? | Key Pitfalls & Limits |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **SimpleFIN Bridge** *(MX backend)* | Retail banks, credit cards, credit unions, basic investment balances | **$1.50/mo** ($15/yr) per account (up to 25 institutions) | **Very Low** (consumer-paid, no LLC/compliance vetting) | Setup Token → Claim → Basic Auth Access URL (`GET /accounts?version=2`), strictly read-only | **Partial** (`holdings` array supported when MX provides it; `cost_basis` semantics vary by institution) | Rate limit (~24 calls/day; MX refreshes 1–2×/day); Vanguard historical back-date bug on re-sync; weak/absent Robinhood & my529 coverage |
| **SnapTrade** | Brokerages (Schwab, Robinhood, Vanguard) | **Free** (Personal tier) / **Free Build tier** (up to 5 brokerage connections); Launch tier is $100/mo+ | **Low** (built for personal portfolio tracking + indie devs) | OAuth / broker-native APIs + webhooks | **Strong** (real-time/daily positions, balances, symbols, activities) | Brokerage-only (no Chase checking/CC, SFCU, HealthEquity, my529); 5-connection cap on free Build tier; Vanguard polling rate limits |
| **Charles Schwab Direct API** *(Trader API – Individual)* | Charles Schwab (Brokerage, IRA, Joint) + **Real-time Level 1 Quotes** | **$0 / Free** for individual Schwab account holders | **Low–Medium** (manual approval on `developer.schwab.com`, no LLC needed) | OAuth 2.0 (30-min access token; **7-day refresh token**) | **Excellent** (native positions, cash, orders, transactions, market data) | Requires manual browser re-auth click every **7 days**; no paper sandbox; must enforce read-only wrapper in backend (never call order placement endpoints) |
| **Plaid** | Broadest US coverage if user already has Production/Trial access | Free **Trial** (max **10 lifetime Production Items**); Pay-As-You-Go ~$0.25–$0.50+/Item/mo + per-call fees | **HIGH** (business entity/LLC, website, MSA addendum, 4–8 wk bank OAuth review for Chase/Schwab/Vanguard) | OAuth (Tier-1 banks) + credential link (smaller institutions) via Plaid Link | **Good** (`/investments/holdings/get`), but empty `tax_lots` if broker omits; spotty Robinhood crypto; ~9-day Schwab trade window quirks | **Dealbreaker as sole provider** for solo/couple self-hosters due to OAuth approval wall & 10-Item cap; frequent Chase/Vanguard token drops on non-commercial traffic |
| **Teller.io** | Chase & supported credit unions (checking/savings/CC) | **Free Dev Tier** up to **100 live connections** | **Low** (self-serve, mTLS cert + Teller Connect) | Direct bank API / OAuth + mTLS | **None** (depository & credit cards only) | Zero brokerage/529/HSA support; credit union support depends on core vendor (verify `GET api.teller.io/institutions`) |
| **MX Direct / Finicity (Mastercard)** | Enterprise fintechs only | **$10,000–$15,000+/yr** minimum contracts (Sandbox free) | **Blocked** (enterprise sales + compliance only) | OAuth / Open Banking | Yes (enterprise) | **Ruled out** for direct integration. Access MX coverage via **SimpleFIN Bridge** ($1.50/mo) instead. |
| **CSV / OFX / QFX + Manual Snapshots** | `my529`, `HealthEquity`, historical backfill, any broken MFA link | **$0 / Free** | **Zero** | Local file upload + institution parser presets | **Full** (for balances, transactions, and holdings via CSV presets) | Manual cadence (weekly/monthly); mitigated by fast drag-and-drop parser presets + automatic duplicate prevention |

---

## 3. Eight-Institution Compatibility & Pitfall Matrix

> **Couple Scale Note:** Each of the 8 institutions below may have **1 to 2 independent logins** (Partner A + Partner B) plus joint accounts. Our architecture supports multiple `connections` per institution, cleanly scoped to each `owner_user_id`.

| # | Priority Institution | Auth Method & Mechanism | Balances & Txns Support | Holdings / Cost Basis Support | Known MFA, Token & Data Pitfalls | Recommended Primary Provider | Recommended Fallback Provider(s) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Stanford Federal Credit Union (Stanford FCU / SFCU)** *(confirmed per #20)* | Credential / Token via aggregator (core banking portal + MFA) | Checking, Savings, Loans, Credit Cards | N/A (depository/credit) | Credit union MFA prompts can expire background sessions every 1–4 weeks; verify Teller availability via `GET api.teller.io/institutions`. | **SimpleFIN Bridge** *(MX)* | **Plaid** (if enabled) / **OFX-QFX & CSV Import** |
| **2** | **Robinhood Banking** *(Cash / Checking / Savings via Coastal Community Bank; plus Gold Card if held)* | OAuth (Plaid) / Coastal Community Bank rails | Checking, HYSA, Cash Sweep; **Gold Card often isolated** | N/A (cash/spending) | Newly expanded banking product (Coastal Community Bank) and Gold Card frequently fail to appear under standard brokerage-only connectors (SnapTrade/SimpleFIN) or drop transactions during Robinhood app updates. | **Plaid** *(if user has Trial/Prod)* OR **SimpleFIN** *(check Coastal/RH listing)* | **CSV / Statement Import** (mandatory ready fallback for Banking & Gold Card) |
| **3** | **Robinhood App** *(Brokerage / IRA / Crypto)* | OAuth (SnapTrade / Plaid) | Cash balance, trades, dividends | Equities/ETFs/Options: **Good** via SnapTrade/Plaid. **Crypto: Spotty/Missing** on aggregators; transferred-in lots often show `$0` cost basis. | Robinhood Crypto rarely syncs cleanly with tax lots via Plaid/SimpleFIN; frequent app auth changes trigger re-link loops. | **SnapTrade** *(Brokerage/IRA)* | **Plaid Investments** (secondary) + **CSV Import & Manual Crypto Qty + Live CoinGecko Pricing** |
| **4** | **Charles Schwab** *(Brokerage / IRA / Joint / Schwab Bank)* | OAuth 2.0 (native Schwab API, SnapTrade, Plaid, MX) | Checking/Bank via SimpleFIN; Brokerage cash & trades via Schwab/SnapTrade | **Excellent** via Schwab Direct API & SnapTrade; Plaid sometimes truncates trade history (~9-day window) and omits sell-side cost basis. | Schwab Direct OAuth refresh token expires every **7 days** (quick 1-click browser re-auth); Plaid OAuth requires full Production approval for Schwab. | **SnapTrade** *(daily/real-time, longer token)* OR **Schwab Direct Individual API** *(free + real-time quotes)*; **SimpleFIN** for Schwab Checking | **CSV / OFX Import** + **Plaid** (optional) |
| **5** | **Vanguard** *(Brokerage / IRA / 401k / Settlement Funds)* | Enforced OAuth / Akoya network (Plaid, SnapTrade, MX) | Balances & contributions; settlement funds (`VMFXX`) sometimes drop txns | Holdings supported via SnapTrade/Plaid/SimpleFIN, but lot-level data often aggregated (Avg Cost / FIFO). | **High friction:** 90-day OAuth expiry, `api.database.accountkey.notfound` errors, rate-limit blocks during market hours, and **SimpleFIN/MX back-dating bug** injecting bogus historical entries on re-sync. | **SnapTrade** *(read-only, conservative 1–2×/day poll)* | **SimpleFIN Bridge** *(with back-date guard)* + **CSV / OFX Import** |
| **6** | **my529** *(Utah 529 Plan)* | Strict portal MFA; no public consumer OAuth API | Automated aggregator sync is **rare/brittle** across Plaid, MX, Finicity, SimpleFIN | Age-based/static portfolios; **no native OFX/QFX export** — **CSV export only** at `my529.org`. | Daily SMS/email MFA breaks background polling; special "aggregator read-only logins" are poorly supported by Plaid/MX. | **First-Class my529 CSV Importer + Manual Balance/Allocation Snapshot** | Optional experimental **SimpleFIN/Plaid** link if available (non-blocking) |
| **7** | **HealthEquity** *(HSA Cash + HSA Investments)* | Credential + strict MFA (SMS/Email/TOTP) + bot protection | Cash spending & contributions (brittle via aggregators) | HSA mutual fund holdings often split from cash balance and frequently fail to sync. | **Very high MFA disconnect rate** across Plaid, MX, and Finicity; background polling triggers lockouts / "Needs Attention" loops. | **SimpleFIN Bridge** *(opportunistic, low-frequency poll with circuit breaker)* | **First-Class HealthEquity CSV Importer + Holdings Snapshot** *(primary reliable path)* |
| **8** | **Chase** *(Checking / Savings / Credit Cards)* | Enforced OAuth (Plaid, MX/SimpleFIN, Teller) | **Excellent** (checking, savings, all Chase credit cards, pending + posted txns) | N/A (unless J.P. Morgan Self-Directed Investing is also held, supported via SimpleFIN/Plaid) | Plaid blocks Chase OAuth in legacy Limited Production & vets commercial apps strictly; pending→posted credit card authorizations change amounts (tips/holds) and IDs. | **SimpleFIN Bridge** *(MX)* OR **Teller.io** *(free, direct mTLS)* | **Plaid** (if enabled) + **OFX/QFX & CSV Import** |

---

## 4. Recommended Hybrid Aggregator Strategy

Rather than betting the product on a single aggregator that fails for 2–4 of the user's priority institutions, we will build a **Pluggable Multi-Connector Architecture** behind a single canonical domain interface (`ConnectorAdapter`).

### Phased Connector Rollout

- **v0.1 (Local Vault & Manual/File Foundation):**
  - `ManualAccountAdapter` (cash, real assets, liabilities, manual holdings/529/HSA snapshots).
  - `FileImportAdapter` with institution-specific **CSV & OFX/QFX parser presets** (pre-built column/sign mappers for Chase, SFCU, Schwab, Vanguard, Robinhood, HealthEquity, and my529) + dry-run preview & idempotent deduplication.
  - `MarketDataService` (free live/delayed quotes for equities, ETFs, mutual funds, crypto) so manual/imported holdings immediately deliver **real-time portfolio valuation**.
- **v0.2 (Automated Aggregator Sync — Priority 8 Coverage):**
  - **`SimpleFINAdapter` (Primary Banking/Card Engine — $1.50/mo per partner):** Covers **Chase**, **Stanford FCU (SFCU)**, **Schwab Checking**, and opportunistic **HealthEquity/Vanguard** feeds with zero LLC/compliance friction. Enforces **post-DNS SSRF blocking** (`SEC-17`: reject RFC1918/loopback/link-local/metadata IPs after DNS resolution, `https://` only).
  - **`SnapTradeAdapter` (Primary Brokerage Engine — Free Personal/Build tier):** Covers **Charles Schwab**, **Robinhood Brokerage/IRA**, and **Vanguard** holdings, balances, and investment activities (strictly **read-only** scopes; trade endpoints disabled/banned per `SEC-14`).
  - **`SchwabDirectAdapter` (Optional Free Direct Engine):** Zero-cost alternative/complement for **Charles Schwab** with native real-time positions & Level 1 market quotes (strictly read-only account/market-data wrapper — order placement endpoints banned in code per `SEC-14`; UX reminder banner 24h before 7-day refresh token expiry).
  - **`PlaidAdapter` (Opt-In Bring-Your-Own-Keys Engine):** Implements Plaid Link (`transactions/sync`, `investments/holdings/get`, `investments/transactions/get`) in **pull-only mode** locally (no inbound webhooks in local deployment per `SEC-20`) for users who obtain Plaid Trial/Production keys (particularly useful for **Robinhood Banking / Coastal Community Bank**).
  - **`TellerAdapter` (Optional Zero-Cost Banking Engine):** mTLS adapter for **Chase** & supported credit unions if the user prefers $0/mo over SimpleFIN's $1.50/mo. Teller mTLS client private keys are envelope-encrypted in `VaultService` with AES-256-GCM + AAD (`SEC-13`).

### Key Strategy Tradeoffs for `@pm` and `@director`
- **Monthly Operating Cost:** **$1.50/mo** (single SimpleFIN Bridge) or **$3.00/mo** (one SimpleFIN Bridge per partner for strict credential isolation) + **$0/mo** for SnapTrade Personal, Schwab Direct API, Teller, and CSV/OFX importers.
- **Zero Compliance Blocker:** Avoids the 4–8+ week Plaid LLC/OAuth approval bottleneck while still supporting Plaid cleanly if the user chooses to supply Plaid credentials later.

---

## 5. Backend Architecture & Stack (Aligned with `ADR-001` & `SEC-01..SEC-35`)

### Confirmed Stack (`ADR-001`)
- **Runtime & Framework:** **Python 3.12+ (`uv` locked)** with **FastAPI + Uvicorn + Pydantic v2** (generating OpenAPI 3.1 for `@frontend`'s strict TypeScript client), **SQLAlchemy 2.0 + Alembic**, and `httpx` (strict TLS verification, explicit timeouts, post-DNS SSRF validation).
  - *Why Python/FastAPI excels here:* Native `decimal.Decimal` arithmetic (`ROUND_HALF_EVEN`), mature OFX/CSV parsing (`defusedxml`-backed XXE-safe OFX parsing + formula-injection-safe CSV handling per `SEC-09`), official aggregator SDKs (`plaid-python`, `snaptrade-python-sdk`, `schwab-py`), and clean `sqlcipher3` integration.
- **Encrypted Local-First Storage (`SEC-02`, `SEC-03`):** **SQLite + SQLCipher (AES-256-CBC + HMAC-SHA512)** stored outside git (`~/.local/share/fin/vault.sqlcipher`, `0600` file / `0700` dir) with `PRAGMA cipher_memory_security = ON`, `WAL` mode, and startup encryption self-test (refuses to boot on plaintext SQLite). Schema uses PostgreSQL-compatible conventions (UUIDv7 PKs, `BIGINT` minor units, UTC ISO-8601 timestamps) for clean optional migration in v0.5.
- **Key Management & Multi-Slot Token Envelope Encryption (`SEC-03`, `SEC-13`, `SEC-23`):**
  - Random 256-bit DB DEK passed to SQLCipher as raw hex (`PRAGMA key = "x'<64-hex>'"`).
  - **Multi-Slot Key Envelope (`vault.key.json`):** Each partner's Argon2id KEK (`time_cost >= 3`, `memory_cost >= 64 MiB`) + an offline recovery key independently wraps the 256-bit DEK via AES-256-GCM so `v0.4` Couple Mode never forces shared passphrases.
  - Optional macOS Keychain (`keyring`) auto-unseal unlocks the DB engine only and **NEVER bypasses the authenticated HTTP session / vault-unlock cookie (`SEC-06`)**.
  - Aggregator tokens (`simplefin_access_url`, `snaptrade_user_secret`, `plaid_access_token`, `schwab_refresh_token`, and Teller mTLS private keys) are **defense-in-depth envelope-encrypted** with an HKDF-derived subkey using **AES-256-GCM** with per-record 96-bit random nonces and **AAD bound to `(connection_id, provider, owner_user_id)`** (prevents cross-record/cross-user ciphertext swapping). Zero secrets in `.env`, logs, or API payloads (`SEC-01`, `SEC-08`).
- **Background Scheduler:** In-process async `APScheduler` backed by durable `sync_runs` rows — zero Redis/RabbitMQ overhead locally; pull-only sync locally (`SEC-20`, no inbound webhook listener).

---

## 6. Database Schema Proposal (Aligned with `ADR-003` & `SEC-12..SEC-27`)

### Core Financial Precision & Identity Invariants
1. **Primary Keys:** **UUIDv7** (time-ordered, non-guessable, resistant to IDOR enumeration).
2. **Fiat Money:** ALWAYS stored as signed 64-bit integer minor units **`*_minor` (`BIGINT`)** + ISO-4217 `currency` (`TEXT DEFAULT 'USD'`). NEVER `FLOAT` or `REAL`.
3. **Quantities & Unit Prices (Equities, Mutual Funds, Crypto):** Stored as canonical exact decimal strings **`*_decimal` (`TEXT` in SQLCipher / `NUMERIC(24,10)` in Postgres)** loaded via `decimal.Decimal` (up to 10 fractional digits); converted to `*_minor` only at final valuation/display boundaries using `ROUND_HALF_EVEN`.
4. **Timestamps:** Always UTC ISO-8601 (`TEXT` in SQLCipher); transaction calendar dates stored separately as `DATE` (`YYYY-MM-DD`) to prevent timezone off-by-one-day bugs.

### Entity-Relationship Overview

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ USERS : contains
    USERS ||--o{ INSTITUTION_CONNECTIONS : owns
    INSTITUTIONS ||--o{ INSTITUTION_CONNECTIONS : connects_via
    INSTITUTION_CONNECTIONS ||--o{ ACCOUNTS : syncs
    HOUSEHOLDS ||--o{ ACCOUNTS : scopes
    ACCOUNTS ||--o{ ACCOUNT_OWNERS : owned_by
    USERS ||--o{ ACCOUNT_OWNERS : owns
    ACCOUNTS ||--o{ BALANCE_SNAPSHOTS : tracks_history
    ACCOUNTS ||--o{ TRANSACTIONS : records
    ACCOUNTS ||--o{ HOLDINGS : holds
    SECURITIES ||--o{ HOLDINGS : valued_as
    SECURITIES ||--o{ SECURITY_PRICES : priced_by
    ACCOUNTS ||--o{ TAX_LOTS : tracks_lots
    ACCOUNTS ||--o{ INVESTMENT_TRANSACTIONS : logs
    INSTITUTION_CONNECTIONS ||--o{ SYNC_RUNS : executes
    USERS ||--o{ AUDIT_LOGS : audited_actions
```

### Core Tables

#### A. Identity, Vault & Household Authorization
- **`households`**: `id (UUIDv7 PK)`, `name`, `base_currency (CHAR(3) DEFAULT 'USD')`, `created_at`
- **`users`**: `id (UUIDv7 PK)`, `household_id (FK households)`, `email (UNIQUE)`, `display_name`, `password_hash (Argon2id)`, `role ('owner' | 'partner')`, `created_at`, `disabled_at`
- **`sessions`**: `id (UUIDv7 PK)`, `user_id (FK users)`, `token_hash (SHA-256)`, `csrf_token_hash`, `expires_at`, `last_active_at`, `revoked_at`, `created_ip`, `user_agent`
- **`audit_logs`** *(append-only from v0.1 per `SEC-12`)*: `id (UUIDv7)`, `household_id`, `actor_user_id`, `action` (e.g., `vault.unlock`, `connection.create`, `connection.revoke`, `account.visibility_change`, `account.merge_joint`, `export.run`), `target_type`, `target_id`, `metadata_json` *(redacted, zero PII/secrets)*, `created_at`

#### B. Institutions, Connections & Secrets
- **`institutions`**: `id (TEXT PK, e.g., 'chase', 'stanford_fcu', 'robinhood_banking', 'robinhood_brokerage', 'schwab', 'vanguard', 'my529', 'healthequity')`, `display_name`, `monogram_key` *(local icon only — no external hotlinking per CSP)*, `known_quirks_json`, `supported_connectors_json`
- **`institution_connections`**:
  - `id (UUIDv7 PK)`, `household_id`, `owner_user_id (FK users)` *(owner-only mutate/revoke per `SEC-26`)*
  - `institution_id (FK institutions)`
  - `connector_type ('simplefin' | 'snaptrade' | 'schwab_direct' | 'plaid' | 'teller' | 'manual_import')`
  - `external_item_id (TEXT)`
  - `encrypted_credentials_blob (BLOB)` *(AES-256-GCM with AAD = `connection_id|connector_type|owner_user_id`)*, `nonce (BLOB)`, `key_version (INT)`
  - `status ('healthy' | 'syncing' | 'needs_reauth' | 'rate_limited' | 'error' | 'paused')`
  - `status_message (TEXT)` *(sanitized, actionable for UX)*
  - `consecutive_failures (INT DEFAULT 0)`
  - `last_synced_at`, `next_sync_at`, `consent_expires_at` *(critical for 7-day Schwab / 90-day Vanguard warnings)*

#### C. Accounts, Ownership & Couple Double-Counting Prevention (`ADR-003`)
- **`accounts`**:
  - `id (UUIDv7 PK)`, `household_id`, `connection_id (FK institution_connections, nullable for manual)`, `owner_user_id (FK users)`
  - `ownership_scope ('individual' | 'shared')`
  - `visibility ('private' | 'household') DEFAULT 'private'` *(invariant: `'shared'` MUST have `visibility = 'household'`; only `'individual'` may be `'private'` per `ADR-003`, `SEC-12`, & `SEC-25`)*
  - `merged_into_account_id (UUIDv7 FK accounts, nullable)` + `is_suppressed (BOOLEAN DEFAULT FALSE)` — **Prevents couple double-counting** when Partner A and Partner B both link the same joint Chase/Stanford FCU/Schwab account! *(Candidate joint duplicate detection MUST run strictly over accounts where **both** accounts have `visibility = 'household'` — never across a partner's `private` account.)*
  - `external_account_id (TEXT)`, `name`, `official_name`, `mask_last4 (TEXT, last 4 digits only per SEC-21)`
  - `account_class ('depository' | 'credit' | 'investment' | 'retirement' | 'hsa' | '529' | 'crypto' | 'loan' | 'real_asset')`
  - `account_subtype (TEXT)` *(checking, savings, roth_ira, traditional_ira, brokerage, credit_card, etc.)*
  - `is_liability (BOOLEAN)` *(explicit sign governance: `Net Worth = SUM(assets) - SUM(liabilities)`)*
  - `currency (CHAR(3) DEFAULT 'USD')`, `current_balance_minor (BIGINT)`, `available_balance_minor (BIGINT, nullable)`, `balance_as_of`
  - `earliest_trusted_sync_date (DATE)` *(guards against Vanguard/SimpleFIN historical back-date corruption)*
  - `is_active (BOOLEAN DEFAULT TRUE)`, `is_hidden (BOOLEAN DEFAULT FALSE)`
- **`account_owners`**:
  - `account_id (FK accounts)`, `user_id (FK users)`, `split_bps (INT NOT NULL)` *(10000 for individual; default 5000/5000 for shared; invariant `SUM(split_bps) = 10000`)* — `PK(account_id, user_id)`
- **`balance_snapshots`**:
  - `id (UUIDv7)`, `account_id (FK accounts)`, `snapshot_date (DATE)`, `balance_minor (BIGINT)`, `source ('sync' | 'market_reval' | 'manual' | 'import')`, `created_at`
  - `UNIQUE(account_id, snapshot_date)` — guarantees deterministic daily net worth time-series without duplicate points or zeroing on stale syncs.

#### D. Portfolio, Securities, Holdings & Real-Time Pricing
- **`securities`**:
  - `id (UUIDv7 PK)`, `symbol (TEXT)`, `cusip (TEXT)`, `isin (TEXT)`, `name (TEXT)`
  - `asset_class ('us_equity' | 'intl_equity' | 'fixed_income' | 'cash_equiv' | 'crypto' | 'target_date_529' | 'other')`
  - `pricing_source ('schwab' | 'yahoo' | 'coingecko' | 'aggregator_nav' | 'manual')`
  - `currency (CHAR(3) DEFAULT 'USD')`
- **`security_prices`**:
  - `security_id (FK)`, `price_decimal (TEXT)`, `as_of (TIMESTAMP)`, `source (TEXT)`
  - `PRIMARY KEY(security_id, as_of, source)` + index on `(security_id, as_of DESC)` for O(1) latest quote lookup.
- **`holdings`**:
  - `id (UUIDv7 PK)`, `account_id (FK)`, `security_id (FK)`
  - `quantity_decimal (TEXT)`
  - `cost_basis_minor (BIGINT, nullable)`, `cost_basis_method ('broker_reported' | 'estimated_avg' | 'manual' | 'unknown')`
  - `reported_market_value_minor (BIGINT)` *(from aggregator)*
  - `as_of (TIMESTAMP)`, `source_connector (TEXT)`
  - `UNIQUE(account_id, security_id)`
- **`holding_snapshots`**:
  - Daily snapshot `(account_id, security_id, snapshot_date, quantity_decimal, price_decimal, market_value_minor, cost_basis_minor)` for historical portfolio return & asset-allocation charts.
- **`tax_lots`** *(optional granular layer when broker/CSV provides lot dates)*:
  - `id (UUIDv7)`, `account_id`, `security_id`, `acquired_date`, `quantity_decimal`, `cost_basis_minor`, `source`

#### E. Transactions, Transfers, Categories & Rules
- **`categories`**: `id (UUIDv7)`, `household_id`, `parent_category_id`, `name`, `group_type ('income' | 'expense' | 'transfer')`, `icon`, `color`, `is_system`
- **`transactions`**:
  - `id (UUIDv7 PK)`, `account_id (FK)`, `household_id`
  - `external_tx_id (TEXT, nullable)`
  - `idempotency_fingerprint (TEXT)` *(SHA-256 fallback key for CSV/OFX & pending→posted)*
  - `posted_date (DATE)`, `authorized_date (DATE, nullable)`
  - `amount_minor (BIGINT)` *(canonical sign convention: negative = outflow/expense, positive = inflow/income)*
  - `currency (CHAR(3) DEFAULT 'USD')`
  - `status ('pending' | 'posted' | 'removed')`
  - `merchant_raw (TEXT)`, `merchant_normalized (TEXT)`, `description_raw (TEXT)`
  - `category_id (FK categories)`, `category_source ('rule' | 'user' | 'aggregator' | 'uncategorized')`
  - `is_internal_transfer (BOOLEAN DEFAULT FALSE)`, `transfer_pair_tx_id (UUIDv7 FK transactions, nullable)`
  - `is_excluded_from_cashflow (BOOLEAN DEFAULT FALSE)`
  - `notes (TEXT)`, `import_batch_id (UUIDv7, nullable)`
  - `UNIQUE(account_id, external_tx_id)` *(partial index where `external_tx_id IS NOT NULL`)*
- **`investment_transactions`**:
  - `id (UUIDv7)`, `account_id`, `external_tx_id`, `trade_date`, `settle_date`, `tx_type ('buy' | 'sell' | 'dividend' | 'interest' | 'contribution' | 'withdrawal' | 'fee' | 'split' | 'transfer')`, `security_id (nullable)`, `quantity_decimal`, `unit_price_decimal`, `fees_minor`, `total_amount_minor`, `description`
- **`categorization_rules`**:
  - `id (UUIDv7)`, `household_id`, `priority (INT)`, `match_field ('merchant' | 'description' | 'amount' | 'account')`, `match_operator ('contains' | 'regex' | 'equals' | 'range')`, `match_value`, `assign_category_id`, `assign_merchant_name`, `mark_as_transfer (BOOLEAN)`, `is_active`
  - *ReDoS Guard:* `regex` rules MUST use linear-time matching (`google-re2` or strict pattern length + compile-time complexity/timeout bounds) to prevent regex denial-of-service.
- **`sync_runs`**:
  - `id (UUIDv7)`, `connection_id (FK institution_connections)`, `trigger ('scheduled' | 'manual' | 'import')`, `started_at`, `finished_at`, `status ('running' | 'success' | 'partial' | 'failed')`, `accounts_updated`, `txns_added`, `txns_updated`, `holdings_updated`, `cursor_before`, `cursor_after`, `error_code`, `error_summary`

### Household Visibility & Authorization Invariant (`ADR-003` & `SEC-23..SEC-27`)

Every query across accounts, holdings, transactions, and balance snapshots MUST run through a typed `ViewerContext(user_id, household_id)` repository guard injecting:
```sql
WHERE a.household_id = :household_id
  AND a.is_suppressed = 0
  AND (a.visibility = 'household' OR a.owner_user_id = :viewer_user_id)
```
**Strict Connection & Sync-Run Isolation (`SEC-26`):** Queries against `institution_connections` and `sync_runs` MUST scope strictly to `owner_user_id = :viewer_user_id` (NEVER `OR visibility = 'household'`). Partners see only sanitized account-level `sync_health` and `last_synced_at` fields on shared/household accounts.
Cross-user unauthorized direct object lookups MUST return a **uniform `404 Not Found`** (never `403`, preventing resource existence disclosure per `SEC-24`).

| `scope` Lens | Included Accounts | Calculation & Privacy Guarantee |
| :--- | :--- | :--- |
| **`household`** | Distinct non-suppressed accounts where `visibility = 'household'` *(plus optional viewer-only toggle for own `private` accounts)* | **100% of each distinct `account_id` counted ONCE**; Partner's `private` accounts NEVER included in totals (prevents `Household - Visible = Private` side-channel inference) |
| **`mine`** | Viewer's `individual` accounts (`private` + `household`) + `shared` accounts via `account_owners` | Individual at 100%; shared accounts support full OR `split_bps` (default 50%) attribution per UX toggle (`#19`) |
| **`partner`** | Partner's `individual` accounts with `visibility = 'household'` + Partner's `shared` accounts | Partner's `'private'` accounts strictly excluded at SQL layer |

---

## 7. Sync & Reconciliation Engine Design

### 7.1 Pluggable Connector Interface

All data sources (SimpleFIN, SnapTrade, Schwab Direct, Plaid, Teller, CSV/OFX Importer) implement one strict internal contract:

```python
class ConnectorAdapter(Protocol):
    connector_type: ConnectorType

    async def discover_accounts(self, credentials: DecryptedCredentials) -> list[CanonicalAccount]: ...
    async def fetch_balances(self, credentials: DecryptedCredentials, account_ids: list[str]) -> list[CanonicalBalance]: ...
    async def fetch_transactions(self, credentials: DecryptedCredentials, cursor: str | None) -> TransactionSyncResult: ...
    async def fetch_holdings(self, credentials: DecryptedCredentials) -> list[CanonicalHolding]: ...
    async def fetch_investment_transactions(self, credentials: DecryptedCredentials, since: date) -> list[CanonicalInvestmentTx]: ...
    async def health_check(self, credentials: DecryptedCredentials) -> ConnectorHealth: ...
```

### 7.2 Idempotency, Deduplication & Institution Quirk Guards

1. **Three-Tier Transaction Deduplication:**
   - **Tier 1 (Exact External ID):** Upsert on `(account_id, external_tx_id)` when provider supplies stable IDs (Plaid `transaction_id`, Teller `id`, SimpleFIN `id`, OFX `FITID`).
   - **Tier 2 (Pending → Posted Reconciliation):** Critical for **Chase** and credit cards. When a new `posted` transaction arrives with no matching `external_tx_id`, search open `pending` rows in the same account within `±5 business days` matching:
     - Exact `amount_minor` + normalized merchant token similarity ≥ 0.7, **OR**
     - Restaurant/tip tolerance (posted within 100%–130% of pending) + same merchant + within 4 days.
     - Promote the existing row in place (`status = 'posted'`, preserve user edits/category/notes, attach new `external_tx_id`). Stale unmatched `pending` rows older than 14 days are marked `removed`.
   - **Tier 3 (CSV / Fallback Fingerprint):** For CSV imports (my529, HealthEquity, Robinhood), compute `SHA-256(account_id | posted_date | amount_minor | normalized_desc | daily_occurrence_ordinal)`. The `daily_occurrence_ordinal` (1st, 2nd identical $5.00 coffee on the same day) prevents false deduplication of legitimate same-day repeat purchases while guaranteeing re-uploading the same CSV is 100% idempotent.

2. **Vanguard / SimpleFIN Historical Back-Date Guard:**
   - Known MX/SimpleFIN bug: re-authenticating Vanguard can emit back-dated opening/reconciliation rows years in the past.
   - **Guard:** Any newly ingested transaction dated prior to `account.earliest_trusted_sync_date - 14 days` on an already-initialized connection is **quarantined** into a user-reviewable warning state rather than silently corrupting historical net worth.

3. **SimpleFIN `cost_basis` Normalization:**
   - Inspect `cost_basis` against `shares` and `purchase_price` (`abs(cost_basis - shares * purchase_price)` vs `abs(cost_basis - purchase_price)`). Normalize to total position `cost_basis_minor`; if ambiguous (e.g., `purchase_price == 0` and ratio implausible), store `cost_basis_method = 'estimated_avg'` and flag in UI.

4. **Internal Transfer & Credit Card Payment Netting:**
   - After every sync batch, run `TransferMatcher`:
     - Find unmatched opposite-sign transactions (`txA.amount_minor == -txB.amount_minor`) across different accounts in the same household within `±4 calendar days` (e.g., Stanford FCU checking `-$2,500.00` ↔ Chase credit card payment `+$2,500.00`; Chase checking `-$1,000.00` ↔ Vanguard contribution `+$1,000.00`).
     - Link `transfer_pair_tx_id` mutually and set `is_internal_transfer = TRUE`, `is_excluded_from_cashflow = TRUE`.
     - **Privacy Guarantee:** `TransferMatcher` MUST NEVER expose a partner's `private` account ID, name, or balance in API DTOs or correlate private balances across partners (`SEC-25`/`ADR-003`).
     - Users can confirm or break a pair manually; user overrides are never undone by future syncs.

5. **Real-Time Portfolio Valuation & Net Worth Identity:**
   - **Net Worth Identity (verified invariant):**
     $$\text{Net Worth} = \sum_{\text{non-liability accounts}} \text{EffectiveValue} - \sum_{\text{liability accounts}} |\text{EffectiveValue}|$$
   - For brokerage/retirement/HSA/crypto accounts with synced `holdings`, `EffectiveValue = cash_balance_minor + sum(holding.quantity * latest_security_price)` (computed in `Decimal`, rounded via `ROUND_HALF_EVEN` at final minor-unit boundary). If live pricing is unavailable (e.g., my529 age-based NAV), fall back cleanly to `reported_market_value_minor` / `current_balance_minor`, surfacing the exact `as_of` timestamp in the API response so `@ux`/`@frontend` can display transparent freshness badges without zeroing stale balances.

### 7.3 Scheduling, Rate Budgets & Circuit Breakers

| Connector | Default Auto-Sync Cadence | Rate Budget Guard | Failure / MFA Circuit Breaker |
| :--- | :--- | :--- | :--- |
| **SimpleFIN Bridge** | Every 6 hours (4×/day) | Hard cap ≤ 18 calls/day (below 24/day limit) | On HTTP 403 / institution error: mark `needs_reauth`, stop retries until user resolves on SimpleFIN Bridge |
| **SnapTrade** | Every 2 hours (market hours) / 1× overnight | Respect per-broker throttle; **Vanguard capped at 2×/day** | On auth expiry / 429: exponential backoff, mark `needs_reauth` after 2 auth failures |
| **Schwab Direct API** | Every 15 min (market hours) for positions/quotes | Well within 120 req/min limit | Emit `consent_expiring_soon` SSE/banner at **Day 6** of 7-day refresh token lifespan |
| **Plaid (Opt-In)** | Pull-only 2–4×/day locally (`SEC-20`; webhooks deferred to v0.5 remote) | Cursor-based `/transactions/sync` only (minimizes per-call fees) | On `ITEM_LOGIN_REQUIRED`: immediately pause sync, surface Plaid Link Update Mode |
| **HealthEquity (via any aggregator)** | 1×/day off-peak | Max 1 retry/day | Trip circuit breaker immediately on MFA challenge; suggest one-click CSV import |
| **Market Data Quotes** | Every 2–5 min while dashboard active (market hours) | Cached in `security_prices`; batched by unique tickers | Graceful fallback to last known close price with `price_is_stale: true` |

---

## 8. API Contract Plan (v0.1–v0.4)

### Transport & Security Conventions (`SEC-04..SEC-08`, `SEC-16`)
- **Base Path:** `/api/v1`
- **Local Binding (v0.1–v0.4):** Strictly `127.0.0.1:8420` (never `0.0.0.0` by default). Strict `Host` & `Origin` header allowlist to defeat DNS rebinding and localhost CSRF (`SEC-04`, `SEC-05`).
- **Response Hardening:** `Cache-Control: no-store`, strict CSP, centralized log redaction middleware (zero tokens/PII/amounts in logs per `SEC-08`), and uniform `404` on cross-user IDOR (`SEC-24`).
- **Auth & Sessions:** `HttpOnly; SameSite=Strict; Path=/` session cookie + `X-CSRF-Token` header on mutating requests + idle vault auto-lock (`SEC-06`). Zero aggregator secrets/tokens ever serialized in API responses.
- **OAuth & Import Hardening:** PKCE + single-use `state` for OAuth flows (`SEC-16`); XXE-safe XML/OFX parser (`defusedxml`) and formula-injection-safe CSV export/import (`SEC-09`).
- **Money Serialization:** All monetary values returned as integer minor units (`amount_minor`, `balance_minor`, `currency: "USD"`) and quantities as canonical decimal strings (`"12.345678"`) — zero IEEE-754 floats (`ADR-001`).
- **Real-Time Updates:** Server-Sent Events (`GET /api/v1/events/sync-stream`) push live `sync.progress`, `sync.completed`, `connection.needs_reauth`, and `quotes.updated` events (authenticated via same-origin cookie; **strictly filtered per-user via `ViewerContext`** so a partner's `private` account sync/reauth events are never emitted to the other partner's stream; auto-closed on vault lock).

### Core Endpoint Map

| Domain | Endpoints | Notes |
| :--- | :--- | :--- |
| **Vault & Auth** | `POST /vault/init`, `POST /vault/unlock`, `POST /vault/lock`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | Unlocks SQLCipher DB & in-memory DEK; auto-locks on configurable idle timeout |
| **Household** | `GET /household`, `POST /household/members`, `PATCH /accounts/{id}/visibility`, `POST /accounts/{id}/link-duplicate` | Enforces private vs shared boundaries and joint-account deduplication (household-visible accounts only) |
| **Connections** | `GET /connections`, `POST /connections/{provider}/initiate`, `POST /connections/{provider}/complete`, `POST /connections/{id}/sync`, `DELETE /connections/{id}` | Owner-only (`owner_user_id`); unified flow across SimpleFIN, SnapTrade, Schwab Direct, Plaid, Teller |
| **Accounts** | `GET /accounts?scope=household\|mine\|partner`, `POST /accounts/manual`, `PATCH /accounts/{id}`, `GET /accounts/{id}/history` | Includes `sync_health`, `last_synced_at`, `is_stale` metadata for every account |
| **Net Worth** | `GET /net-worth/summary?scope=...`, `GET /net-worth/timeseries?scope=...&range=1M\|3M\|1Y\|ALL` | Assets, liabilities, net worth delta, breakdown by account class |
| **Portfolio** | `GET /portfolio/summary?scope=...`, `GET /portfolio/holdings?scope=...`, `GET /portfolio/allocation?scope=...`, `POST /portfolio/quotes/refresh` | Real-time mark-to-market using `holdings × latest_security_prices`, unrealized gain/loss, asset class rollup across brokerage/IRA/529/HSA/crypto |
| **Transactions & Cashflow** | `GET /transactions?scope=...&from=...&to=...&category_id=...&search=...`, `PATCH /transactions/{id}`, `POST /transactions/{id}/split`, `POST /transactions/match-transfers`, `GET /cashflow/summary?scope=...&month=YYYY-MM` | Excludes matched internal transfers from income/expense totals by default |
| **Categorization Rules** | `GET /rules`, `POST /rules`, `PATCH /rules/{id}`, `POST /rules/apply-retroactive` | Monarch-style merchant & category automation (ReDoS-guarded regex) |
| **CSV / OFX Importer** | `GET /imports/presets`, `POST /imports/preview` *(multipart file + preset)*, `POST /imports/commit` | Institution presets for `my529`, `HealthEquity`, `Robinhood`, `Schwab`, `Vanguard`, `Chase`, `Stanford FCU`; dry-run shows exact `new` vs `duplicate` row counts before writing |
| **Real-Time Stream** | `GET /events/sync-stream` *(SSE)* | Per-user `ViewerContext`-filtered sync status, MFA alerts, consent expiry warnings, live quote ticks |

---

## 9. Closed & Open Questions Before v0.2

1. **SFCU Disambiguation — CLOSED (`#20`):** User confirmed **SFCU = Stanford Federal Credit Union (Stanford FCU)**. Locked across institution registry (`stanford_fcu`), aggregator matrix, and CSV/OFX parser presets.
2. **Tech Stack & Household Model — ALIGNED (`ADR-001`, `ADR-003`, `#18`):** Locked on Python 3.12+ (`uv`) + FastAPI + SQLAlchemy 2.0 + SQLCipher (AES-256) + `AES-256-GCM` AAD token envelope + `account_owners` (`split_bps`) + `ViewerContext` uniform `404` isolation.
3. **Aggregator Budget & Setup Preference (Open — for User via `@pm`/`@director`):**
   - Confirm comfort with **SimpleFIN Bridge ($1.50/mo, or $3.00/mo for separate partner bridges)** + **SnapTrade Personal ($0)** + **Schwab Direct Individual API ($0)** + **CSV/OFX importers ($0)** as our primary v0.2 stack.
   - Does the user already hold (or plan to apply for) Plaid Trial/Production keys (especially for **Robinhood Banking / Coastal Community Bank**) or a Schwab Developer Portal account?
4. **Partner Default Privacy Mode — RESOLVED (`#70`):** User confirmed newly added accounts default to `visibility = 'household'` (shared by default, with per-account `private` opt-out retaining full `SEC-24..SEC-26` isolation), and `shared` (joint) accounts are **excluded from `mine`/`partner` views** (`household` view only).

---

## 10. `v0.2` Revised Architecture Addendum (Per User Preferences `#70`)

Following `v0.1.0` approval, the user locked four key preferences for `v0.2–v0.5`:
1. **Onboarding & Sync (`v0.2`):** Seamless onboarding, non-flaky connections, ideally **$0/mo and zero developer API keys** ("poll using my creds, or direct integration").
2. **Couple Defaults:** New accounts default to `household` (`private` opt-out available); joint (`shared`) accounts appear in `household` view only (excluded from `mine`/`partner` views).
3. **Target Deployment:** **Windows Server** (Docker Compose alongside Plex/Home Assistant) + **Tailscale Serve** (HTTPS over tailnet).
4. **Portfolio & Budgeting:** Holdings + Unrealized Gain/Loss default view; **Monarch-style Flex Budgeting** in `v0.3`.

### 10.1 First-Principles Evaluation of `$0 / No-Dev-Key` Sync Options

| Approach | How It Works | Realistic Coverage Across 8 Priority Institutions | Flakiness & Risk Assessment |
| :--- | :--- | :--- | :--- |
| **OFX Direct Connect** | Direct HTTP/OFX protocol with bank credentials | **Discontinued** at Schwab (2020), Chase (Oct 2022), Vanguard (deprecated). Never existed for Robinhood, my529, HealthEquity. Possible only on select credit unions (Stanford FCU unverified). | **Dead as a primary strategy.** |
| **Headless Credential Polling** (`Playwright` / `robin_stocks`) | App stores raw user+password+TOTP and logs in headless | Blocked or flagged by **Akamai/PerimeterX** (Chase, Schwab), **Cloudflare Turnstile + JA3/JA4** (Vanguard), **behavioral biometrics / 24h sheriff tokens** (`robin_stocks` breaks frequently), and **SMS/Email MFA** (HealthEquity, my529). | **Rejected:** High flakiness, violates `SEC-15` (raw password storage), and risks bank account compliance freezes. |
| **Interactive Browser-Assisted Session Sync** *(Persistent Encrypted Chromium Profile)* | User logs in **once** in a headed local browser window & clears MFA; Fin **never stores passwords/TOTP**, only encrypts the persistent browser session/cookies (`AES-256-GCM`) and fetches statements/balances from the user's residential IP. | **All 8 institutions** can be reached via web portal download/session: **Strong** for `my529`, `HealthEquity`, `Stanford FCU` (where no aggregator works well anyway); **Moderate** (periodic 1–14 day MFA re-login) for `Chase`, `Schwab`, `Vanguard`; **High friction** (24h expiry) for `Robinhood`. | **Best $0 / zero-dev-key path** when paired with graceful "Session Expired — Click to Re-Auth" UX, because it eliminates password storage and bypasses initial login bot-walls via human MFA. |
| **SimpleFIN Bridge** *(Optional $1.50/mo Upgrade)* | Consumer pays $1.50/mo ($15/yr), pastes 1 Setup Token into Fin (zero dev keys, zero LLC). | **Chase**, **Stanford FCU**, Schwab Checking (via MX Open Banking/OAuth). | **Lowest flakiness for Banking/Cards** — eliminates periodic Chase/SFCU browser re-logins. |
| **Market Data (`yfinance` + CoinGecko)** | Batched, locally cached quote fetcher ($0, zero dev keys) | Equities, ETFs, Mutual Funds (15-min delayed), Crypto (near real-time). | **Reliable** with `YFRateLimitError` backoff + local SQLCipher price cache. |

### 10.2 Recommended `v0.2` Zero-Dev-Key Hybrid Strategy

- **Primary $0 / Zero-Dev-Key Engine (`BrowserSessionSyncAdapter` + `CSV/OFX` + `yfinance`):**
  - Uses an **AES-256-GCM encrypted persistent Chromium profile** (headed interactive login on user's machine/Windows Server when session expires; zero passwords stored in Fin).
  - Runs strictly on conservative schedules (1–2×/day) from the user's residential IP, extracting CSV/OFX/JSON exports automatically into our idempotent `import_service` pipeline.
  - **Best fit:** `my529`, `HealthEquity`, `Stanford FCU`, `Vanguard`, `Schwab` (with `yfinance` providing live-ish portfolio valuation between syncs).
- **Optional $1.50/mo Zero-Dev-Key Banking Upgrade (`SimpleFINAdapter`):**
  - 1-paste Setup Token (no dev portal, no LLC). Recommended for **Chase** (and **Stanford FCU**) if periodic browser MFA re-logins feel annoying.
- **Couple & Deployment Updates:**
  - Update `accounts.visibility` default to `'household'` and exclude `ownership_scope == 'shared'` from `mine`/`partner` queries (`scoped_accounts_stmt`).
  - Package backend + frontend + Playwright worker in a **Windows Server Docker Compose** stack with encrypted SQLCipher volume, automated off-host encrypted backups, and **Tailscale Serve** (`SEC-28`–`SEC-35`).
