# MVP Requirements & Acceptance Criteria (v0.1 – v0.2)

> **Status:** v1.2 (v0.1.0 released; updated with locked user preferences from `#70` for `v0.2–v0.5` Gate 2)  
> **Owner:** Product Management (`pm`)  
> **Scope:** Functional requirements, non-functional requirements, exit acceptance criteria for **v0.1 (Foundation & Local Vault)** and **v0.2 (Aggregator Sync & Priority Institutions)**, graceful degradation strategy for the 8 priority institutions, and resolved/open user questions.

---

## 1. Functional Requirements — v0.1 (Foundation & Local Vault)

### FR-101: Local Encrypted Vault & Session Security
- The user can initialize a local financial vault protected by a master passphrase (with optional OS Keychain / Touch ID unlock on macOS per security architecture).
- All sensitive data at rest (financial database, institution tokens, imported raw statements) is encrypted.
- The user can manually lock the vault at any time, and the vault auto-locks after a configurable idle timeout (default: 15 minutes).

### FR-102: Institution & Account Directory
- Support pre-configured profiles for the **8 priority institutions** plus generic custom institutions:
  - `Stanford Federal Credit Union (Stanford FCU)`, `Robinhood bank`, `Robinhood app`, `Charles Schwab`, `Vanguard`, `my529`, `HealthEquity`, `Chase`.
- Support core account types grouped under **Assets** and **Liabilities**:
  - **Cash / Banking (Asset):** Checking, Savings, Money Market, Cash Management.
  - **Investments (Asset):** Taxable Brokerage, Traditional/Roth IRA, 401(k)/403(b), 529 Plan, HSA, Crypto.
  - **Credit & Debt (Liability):** Credit Card, Loan/Mortgage (extensible).
- Every account records:
  - `institution_id`, `account_type`, `tax_treatment` (`taxable`, `tax_deferred`, `tax_free`, `none`), `currency` (default USD).
  - `data_source_mode` (`aggregator`, `file_import`, `manual`).
  - Couple-ready metadata: `owner_user_id`, `ownership_scope` (`individual` | `shared`), `visibility` (`household` [default for newly added accounts] | `private` opt-out; invariant: `shared` requires `household`), and `merged_into_account_id` (prevents double-counting when both partners link the same joint login). **Joint (`shared`) accounts appear in `Household` view only** and are excluded from individual `Mine`/`Partner` views (`#70`, `ADR-003`, `SEC-23`–`SEC-27`).
- Support archiving/closing accounts while preserving historical balance snapshots and transactions.

### FR-103: Universal File Import (CSV / OFX / QFX)
- Users can upload CSV, OFX, or QFX files exported from any of the 8 priority institutions.
- Provide institution-specific column mapping presets (plus a custom column mapper for unseen formats) for both **transactions** and **holdings/positions** CSVs.
- Display an **Import Preview** before committing: row count, date range, detected new rows, detected duplicates to skip, and any parse warnings.
- **Idempotent Deduplication:** Re-importing an overlapping date range must never create duplicate transactions (matched via external transaction ID if present, or deterministic fingerprint of account + posted date + amount + normalized description).
- **Batch Rollback:** Every import creates an `import_batch_id` allowing the user to undo an erroneous import cleanly.

### FR-104: Manual Balance & Holdings Snapshots
- Users can record point-in-time balance updates or holdings quantities/values for any account (essential for historical backfill and institutions without live feeds).
- Each manual update appends a timestamped balance/holding snapshot rather than destroying prior history, preserving the net worth timeline.

### FR-105: Unified Transaction Ledger
- Display all transactions across accounts in reverse chronological order with fast search and filtering by: date range, account, institution, category, amount range, status (`pending` vs. `posted`), and transfer/excluded flag.
- Users can edit a transaction's category, display merchant name, notes, tags, and `is_transfer` / `exclude_from_spending` flags.
- Clearly visually distinguish `Pending` transactions from `Posted` transactions.

### FR-106: Baseline Net Worth & Portfolio Summary
- **Net Worth Card:** Total Assets, Total Liabilities, and Net Worth (`Assets - Liabilities`) calculated with exact decimal precision.
- **Account Breakdown:** Grouped view of accounts by category (Cash, Investments, Retirement/Tax-Advantaged, Credit Cards/Debt) showing current balance, data source badge, and `last_updated_at`.
- **Holdings Table (Default Portfolio View):** Consolidated view of investment positions across brokerage/IRA/529/HSA/crypto accounts showing symbol/name, account, quantity, unit price, market value, **Unrealized Gain/Loss** (`$` and `%`), and weight (% of portfolio), with drill-down for detailed cost-basis, tax-lot, and asset-allocation specifics (`#70`).

### FR-107: Privacy Mode & Data Portability
- **Privacy Blur Toggle:** One-click UI toggle (and keyboard shortcut) that masks all monetary figures across the app for screen-sharing or public viewing.
- **Backup & Export:** One-click export of an encrypted vault backup as well as portable standard CSV/JSON exports of accounts, transactions, and holdings.

---

## 2. Functional Requirements — v0.2 (Aggregator Sync & Priority Institutions)

### FR-201: Provider-Agnostic Aggregator Layer (`$0 / No-Dev-Key-First` — Aligned with `#76`)
- Abstract external financial data providers behind a unified internal adapter interface (`discover_accounts`, `fetch_balances`, `fetch_transactions`, `fetch_holdings`, `fetch_investment_transactions`, `health_check`).
- **Primary (`$0/mo`, zero dev keys):** **Interactive Browser-Assisted Session Sync** — user logs in once and clears MFA in a local headed Chromium window; **zero passwords or TOTP secrets are stored** (`SEC-15`); persistent browser session state is encrypted with `AES-256-GCM` and runs 1–2×/day from residential IP to pull CSV/OFX/balances into the idempotent pipeline.
- **Optional Non-Flaky Upgrade (`$1.50/mo` per partner, zero dev keys):** **SimpleFIN Bridge** (1-paste Setup Token) for `Chase` / `Stanford FCU` if 24h–14d browser MFA re-logins are undesirable; optional BYOK **SnapTrade / Schwab Direct / Plaid** adapters remain pluggable if ever desired.
- **First-Class Manual CSV / OFX / QFX Importer + Manual Snapshots:** Always-available primary/fallback path.
- **Explicitly Rejected:** OFX Direct Connect (sunset at Chase/Schwab/Vanguard) and headless credential/password polling.
- Enforce **strict read-only scopes** on all aggregator/session connections (trade/order/transfer actions disabled/banned in code per `SEC-14`).

### FR-202: Guided Connection Flow for the 8 Priority Institutions
- Provide a dedicated "Connect Accounts" flow listing the 8 priority institutions upfront with clear expectations (supported data types: balances, transactions, holdings; expected auth method: OAuth vs. credential+MFA vs. import fallback).
- If an institution fails to link or is unsupported by active aggregators, immediately offer a seamless **Fallback Setup** (guided CSV/OFX import or manual tracking) so the user never hits a dead end.
- Support connecting multiple logins for the same institution (preparing for partner accounts in v0.4).

### FR-203: Automated & On-Demand Sync Engine
- Run scheduled background syncs (configurable interval, respecting aggregator rate limits and cost guardrails) plus user-triggered **"Sync Now"** (per institution or all connected institutions).
- Perform incremental transaction fetching (cursor-based where supported) and gracefully reconcile pending transactions transitioning to posted (avoiding temporary duplicates when pending amounts/dates adjust).
- Capture daily historical balance and holdings snapshots automatically upon sync.

### FR-204: Sync Health, Freshness, Quirk Guards & Error Recovery
- Surface a clear status badge per institution connection:
  - `Healthy` — synced within freshness window.
  - `Syncing` — active job in progress.
  - `Action Required (Re-auth / MFA)` — expired OAuth token or institution MFA challenge, with one-click Reconnect CTA (including proactive **consent-expiry warnings** at Day 6 for 7-day Schwab Direct tokens and prior to 90-day Vanguard OAuth expiry).
  - `Degraded / Rate-Limited` — temporary upstream/rate-limit error with retry timestamp, circuit breaker protection (e.g., pausing aggressive retries on HealthEquity MFA loops), and sanitized diagnostic message.
  - `Import / Manual` — user-managed via CSV/OFX/manual updates, with optional reminder cadence (e.g., "Last updated 32 days ago — Import latest `my529` CSV").
- **Historical Data Protection (Vanguard/SimpleFIN Back-Date Guard):** Quarantine newly ingested transactions dated unexpectedly far prior to an initialized account's earliest trusted sync date for user review instead of silently corrupting historical net worth.
- Mark synced balances as **Stale** when `last_synced_at` exceeds a configurable threshold (default: 24 hours) without zeroing out last known balances.

### FR-205: Cross-Source Reconciliation (v0.1 Import → v0.2 Live Sync)
- When a user connects a live aggregator to an account that already has v0.1 imported/manual history:
  - Match and bind the external aggregator account to the existing local account (rather than forcing duplicate accounts).
  - Deduplicate overlapping transactions across the transition window.
  - Preserve historical balance snapshots prior to the live connection date.

### FR-206: Automated Transfer & Credit Card Payment Detection
- Automatically identify likely internal transfers between the user's own accounts (e.g., Chase Checking → Chase Credit Card payment, SFCU Checking → Robinhood brokerage transfer) using opposite-sign amount matching within a configurable date window (e.g., ±5 business days).
- Flag matched pairs as `Transfer` (excluded from income/expense cashflow totals) while allowing user override.

### FR-207: Portfolio Valuation & Market Data Refresh
- Fetch near-real-time / intraday market quotes (configurable cadence, e.g., every 5–15 min during US market hours + on-demand refresh) for publicly traded tickers (stocks, ETFs, mutual funds, major crypto).
- Recalculate live portfolio value and net worth using `synced_quantity × latest_market_price` for tickered assets, while falling back cleanly to the institution's last reported NAV/value for non-tickered funds (common in `my529` age-based portfolios and some `HealthEquity` HSA mutual funds).

---

## 3. Non-Functional Requirements (NFRs)

| Category | Requirement | Verification / Target |
| :--- | :--- | :--- |
| **Security (P0)** | Localhost-only binding (`127.0.0.1`) in v0.1–v0.4; SQLCipher encrypted DB & envelope-encrypted secrets at rest; zero secrets/tokens/PII in logs, `localStorage`, or git; read-only aggregator tokens & zero raw credential scraping; CSRF/Origin/DNS-rebinding protections; default-private couple isolation. | Must pass `@sec-eng` `SEC-01`–`SEC-12` (v0.1) and `SEC-13`–`SEC-22` (v0.2) checklists before milestone sign-off. |
| **Financial Accuracy** | Zero floating-point rounding errors: store monetary amounts in exact fixed-precision decimal or integer minor units; preserve full share-quantity precision (up to 8 decimal places for fractional shares/crypto). | Unit & property tests verifying `Assets - Liabilities == Net Worth` and zero drift across 10,000+ transactions. |
| **Data Integrity** | All sync and import operations execute atomically; re-running any sync or import is strictly idempotent; raw import/sync metadata retained for troubleshooting. | Automated idempotency tests for double-import and repeat-sync scenarios. |
| **Performance** | Local UI remains snappy at multi-year household scale (50,000+ transactions, 500+ holdings, 30+ accounts). | Dashboard load < 500ms; transaction search/filter < 150ms; sync runs asynchronously without blocking UI. |
| **Offline Resilience** | Full read, search, categorization, and analytics availability when offline using last synced local data. | App launches and renders complete dashboard with network disconnected, clearly indicating offline/cached status. |
| **Observability & Audit** | Clear, user-readable sync logs (timestamp, provider, added/updated counts, sanitized error codes) without exposing tokens or account numbers. | User can inspect last 20 sync attempts per institution in Sync Health view. |

---

## 4. Priority Institutions & Graceful Degradation Strategy

All 8 priority institutions must be trackable from **v0.1** (via import/manual) and upgraded to automated sync in **v0.2** wherever reliable aggregation exists.

### 4-Tier Graceful Degradation Ladder
To guarantee zero blind spots, every institution maps to the highest reliable tier available:
- **Tier 1 — Official OAuth / Primary Aggregator:** Automated sync for balances, transactions, and/or holdings with stable tokenized auth.
- **Tier 2 — Specialist / Secondary Aggregator or Direct API:** Used when the primary aggregator lacks holdings detail or institution coverage (exact providers TBD via `@backend`'s compatibility matrix).
- **Tier 3 — Guided Statement / File Import (CSV / OFX / QFX):** One-click institution preset with deduplication and gentle monthly/weekly staleness reminders.
- **Tier 4 — Manual Snapshot + Live Price Tracking:** User enters share quantities (or lump balance); app automatically updates market value via price feeds for tickered holdings.

### 8-Institution Product Coverage & Fallback Matrix *(Aligned with `@backend` `#76` — `$0 / Zero-Dev-Key` First)*

| # | Institution | Expected Accounts & Data Needed | Confirmed Aggregator & Bot/MFA Risks | Target v0.2 Primary Path (`$0`, Zero Dev Keys) | Optional Upgrade / Hardened Fallback |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | **Stanford Federal Credit Union (Stanford FCU)** *(confirmed)* | Checking, Savings, Loans, Credit Cards (balances + txns) | Credit union MFA sessions expire every 1–4 weeks; OFX Direct Connect not available. | **Interactive Browser Session Sync** *(1–4 wk session)* | **SimpleFIN Bridge** *($1.50/mo, 1-paste token)* or **Manual OFX/QFX & CSV** |
| 2 | **Robinhood Banking** *(Coastal Community Bank / Gold Card)* | Cash / Checking / HYSA / Gold Card (balances + txns) | Newer banking rails & Gold Card often absent from third-party aggregators; 24h–14d session expiry. | **Interactive Browser Session Sync** *(guided re-auth on expiry)* | **Manual CSV / Statement Import + Manual Balance** *(or opt-in BYOK Plaid)* |
| 3 | **Robinhood App** *(Brokerage / IRA / Crypto)* | Equities, ETFs, Options, IRA, Crypto (holdings, trades, dividends) | 24h sheriff-token / MFA re-auth; crypto tax lots often incomplete on aggregators. | **Interactive Browser Session Sync** + **`yfinance` / CoinGecko Live Quotes** | **Manual CSV Import + Manual Crypto Qty** *(or opt-in $0 SnapTrade)* |
| 4 | **Charles Schwab** *(Brokerage / IRA / Joint / Checking)* | Brokerage/IRA holdings & trades; Checking balances/txns | OFX Direct Connect sunset (2020); Akamai bot checks block headless scraping. | **Interactive Browser Session Sync** *(headed login, residential IP)* + **`yfinance` Quotes** | **Manual Schwab CSV / OFX Import** *(or optional $0 Schwab Direct / SnapTrade)* |
| 5 | **Vanguard** *(Brokerage / IRA / 401k / Settlement)* | Holdings, balances, contributions (`VMFXX` settlement) | Cloudflare Turnstile + JA3 checks block headless bots; SimpleFIN/MX has historical back-date bug. | **Interactive Browser Session Sync** *(headed login, conservative 1×/day)* + **`yfinance` Quotes/NAV** | **Manual Vanguard OFX/CSV Import** *(or SimpleFIN w/ back-date quarantine)* |
| 6 | **my529** *(Utah 529 Plan)* | 529 balances, contributions, age-based/static allocations | Strict SMS/email MFA; **no native OFX/QFX export** — `my529.org` exports **CSV only**. | **Interactive Browser Session Sync (`my529` CSV pull)** | **Manual `my529` CSV Importer + Balance Snapshot** *(monthly reminder)* |
| 7 | **HealthEquity** *(HSA Cash + Investments)* | HSA cash spending/contributions + invested mutual funds | Very high MFA disconnect loops & bot walls across Plaid/MX/Finicity. | **Interactive Browser Session Sync** *(user clears MFA once; pulls CSV/balances)* | **Manual HealthEquity CSV Importer + Fund NAV Quotes** |
| 8 | **Chase** *(Checking / Savings / Credit Cards)* | Checking, savings, credit cards (pending + posted txns) | OFX Direct Connect sunset (2022); Akamai bot checks; pending→posted CC authorizations shift amounts/IDs. | **Interactive Browser Session Sync** *(re-auth prompt on expiry)* | **SimpleFIN Bridge** *($1.50/mo, 1-paste token)* or **Manual QFX/OFX & CSV** |

---

## 5. Acceptance Criteria

### v0.1 Exit Criteria (Foundation & Local Vault)
- [ ] **Vault Security:** A new user can create an encrypted local vault, lock it, and unlock it; restarting the app requires unlock (or verified OS Keychain session); database file on disk is unreadable without the vault key; app binds strictly to `127.0.0.1`.
- [ ] **Account Coverage:** User can configure accounts for all 8 priority institutions across Checking, Savings, Credit Card, Brokerage, IRA, 529, HSA, and Crypto types, with ownership/visibility fields persisted in schema.
- [ ] **Import & Deduplication:** User can import sample CSV/OFX files for at least 3 distinct account types (banking, credit card, brokerage holdings), preview parsed rows, commit them, and re-import the exact same file with **0 duplicate transactions created**. User can roll back an import batch cleanly.
- [ ] **Manual Snapshots:** User can log manual balance/holdings updates (e.g., for `my529` and `HealthEquity`) and see historical snapshots preserved in the net worth summary.
- [ ] **Ledger Usability:** User can search, filter, recategorize, and flag internal transfers across 10,000+ seeded transactions with < 150ms filter response time.
- [ ] **Accuracy & Privacy:** `Net Worth == Sum(Assets) - Sum(Liabilities)` matches exact decimal totals; Privacy Blur masks all dollar values on screen; full encrypted backup & CSV export succeed.
- [ ] **Security Sign-off:** All `@sec-eng` v0.1 P0 controls pass verification.

### v0.2 Exit Criteria (Aggregator Sync & Priority Institutions)
- [ ] **Multi-Provider Architecture:** Aggregator adapter layer supports at least the recommended primary aggregator (plus secondary/fallback provider if recommended by `@backend`) with strictly read-only scopes and encrypted token storage.
- [ ] **8-Institution End-to-End Coverage:** Every one of the 8 priority institutions is explicitly mapped and testable in the UI—either via live aggregator connection (sandbox/live) or via its documented Tier 3/4 guided fallback—with zero dead ends.
- [ ] **Sync Lifecycle & Idempotency:** Running sync twice back-to-back produces 0 duplicate transactions and 0 corrupted holdings; pending transactions reconcile cleanly when posted.
- [ ] **Cross-Source Upgrade:** Linking a live feed to an existing v0.1 CSV-imported account merges cleanly without duplicating historical transactions or double-counting balances.
- [ ] **Sync Health Visibility:** Every account displays its source badge, `last_synced_at`, stale warning (>24h), and actionable recovery prompt when a simulated MFA/re-auth error occurs.
- [ ] **Transfer Detection:** Paired outflows/inflows across linked accounts (e.g., Checking → Credit Card payment) are automatically flagged as `Transfer` and excluded from monthly expense totals.
- [ ] **Portfolio Pricing:** Tickered holdings refresh market prices automatically and recalculate portfolio & net worth accurately; non-tickered holdings gracefully fall back to last reported balance/NAV.
- [ ] **Security Sign-off:** All `@sec-eng` v0.2 P0 controls (token encryption, webhook/OAuth state validation, secret scrubbing) pass verification.

---

## 6. User Decisions & Open Questions

### Resolved (`#20` & `#70`)
- **SFCU Bank Disambiguation:** Confirmed as **Stanford Federal Credit Union (Stanford FCU)**.
- **Onboarding & Sync Preference:** Seamless onboarding, non-flaky connections, ideally **$0/mo and no dev keys required** (evaluating local encrypted-vault / browser-assisted session sync & direct integrations vs. SimpleFIN $1.50/mo for Gate 2 `ADR-002` v2).
- **Couple Defaults:** Newly added accounts default to **`household` (Shared by default)** with per-account `private` opt-out; **Joint (`shared`) accounts are excluded from individual `Mine`/`Partner` views** (appear in `Household` view only).
- **Target Deployment & Remote Access:** **Windows 10 home server** (Docker Desktop / WSL2 Compose + SQLCipher volume + automated encrypted backups) + **Tailscale Serve (HTTPS over tailnet)**.
- **Portfolio Default View:** **Holdings + Unrealized Gain/Loss** (with drill-down detailed view for cost-basis/lot/allocation specifics).
- **Budgeting Style (`v0.3`):** **Monarch-style Flex Budgeting** (Fixed, Non-Monthly, and Flexible "Safe to Spend" buckets).

### Remaining Open Questions (Low Priority — `v0.2–v0.3` Extensibility)
1. **Additional Asset Classes:** Beyond the 8 listed institutions (and Robinhood Crypto), do you anticipate tracking self-custody crypto wallets, employer equity (RSUs/stock options), real estate/mortgages, or vehicles?
2. **Realized Capital Gains / Tax-Lot Detail:** In the portfolio drill-down view, do you need full **tax-lot level cost basis (FIFO / Specific ID)** and realized capital gains reporting, or is position-level unrealized gain/loss + asset allocation sufficient?
