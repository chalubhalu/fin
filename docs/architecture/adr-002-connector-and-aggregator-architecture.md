# ADR-002: Extensible Connector & Hybrid Aggregator Architecture

- **Status:** Proposed v2 — Gate 2 Revision (Updated for User `#70` Constraints: $0/mo Target, Zero Dev Keys, Non-Flaky Connections)
- **Date:** 2026-11-25
- **Owner:** Tech Lead (`tech-lead`)
- **Reviewers:** `@backend`, `@sec-eng`, `@pm`, `@director`

---

## Context

Fin must aggregate real-time portfolio holdings, balances, and bank/credit card transactions across **8 priority institutions**:
1. **Stanford Federal Credit Union (Stanford FCU / SFCU)** *(confirmed by user)* — Checking, Savings, Loans, Credit Cards
2. **Robinhood Banking** *(Coastal Community Bank rails / Cash / Spending / Gold Card)*
3. **Robinhood App** — Brokerage, IRA, Crypto
4. **Charles Schwab** — Brokerage, IRA, Joint, Schwab Bank
5. **Vanguard** — Brokerage, IRA, 401(k), Settlement Funds
6. **my529** (Utah 529 Education Savings)
7. **HealthEquity** — HSA (Cash + Mutual Fund Investments)
8. **Chase** — Checking, Savings, Credit Cards

### Empirical Personal-Use Aggregator Pitfalls (from `docs/engineering/backend-plan.md`)
A realistic evaluation of consumer aggregators for a self-hosted personal/couple app surfaces a critical pitfall: **relying solely on Plaid will block v0.2 before all 8 institutions work**:
- Plaid sunset its legacy 100-item free Development environment; legacy Limited Production (200 calls) blocks US OAuth banks (Chase, Schwab, Vanguard, Robinhood).
- Plaid's newer Trial Plan caps at **10 lifetime Production Items** — too tight for a couple spanning 8 institutions (10–16 Items across both partners). Clearing Production OAuth for Chase, Schwab, and Vanguard requires business entity verification (LLC/EIN), MSA addendum, branded app assets, and 4–8+ week manual bank reviews where personal self-hosted apps are routinely rejected or stuck.
- Meanwhile, **my529** offers CSV-only exports (no native OFX/QFX, strict daily MFA) and **HealthEquity** suffers chronic MFA disconnect loops across all aggregators (Plaid, MX, Finicity).

---

## Decision

### 1. Uniform Pluggable `InstitutionConnector` Abstraction
All external financial data sources implement a strict, read-only domain contract in `backend/app/connectors/base.py`:

```python
class ConnectorCapability(StrEnum):
    BALANCES = "balances"
    TRANSACTIONS = "transactions"
    HOLDINGS = "holdings"
    INVESTMENT_TRANSACTIONS = "investment_transactions"
    TAX_LOTS = "tax_lots"
    INCREMENTAL_CURSOR = "incremental_cursor"
    OAUTH_LINK = "oauth_link"
    FILE_IMPORT = "file_import"
    MANUAL = "manual"

class InstitutionConnector(Protocol):
    provider_id: str
    capabilities: frozenset[ConnectorCapability]

    async def health_check(self, creds: DecryptedCredentials) -> ConnectionHealth: ...
    async def fetch_accounts(self, creds: DecryptedCredentials) -> list[ExternalAccount]: ...
    async def fetch_balances(self, creds: DecryptedCredentials, account_ids: list[str]) -> list[ExternalBalance]: ...
    async def fetch_transactions(
        self, creds: DecryptedCredentials, cursor: str | None, since: date | None
    ) -> TransactionSyncBatch: ...
    async def fetch_holdings(self, creds: DecryptedCredentials) -> list[ExternalHolding]: ...
    async def fetch_investment_transactions(
        self, creds: DecryptedCredentials, since: date
    ) -> list[ExternalInvestmentTx]: ...
```

**Hard Security Invariants (`SEC-09`, `SEC-13`–`SEC-22`)**:
- **Strict Read-Only Enforcement (`SEC-14`)**: Connectors are strictly read-only. Transfer, payment initiation, trade/order execution, and unnecessary `auth` scopes/endpoints are explicitly banned and validated by unit tests.
- **Zero Raw Institution Credentials (`SEC-15`)**: Fin NEVER collects, stores, or transmits bank/brokerage usernames, passwords, or MFA codes, and NEVER performs headless-browser scraping. Gaps degrade safely to CSV/OFX/manual import.
- **Envelope Encryption (`SEC-13`)**: All persisted aggregator credentials (SimpleFIN Access URL, SnapTrade `userSecret`, Schwab OAuth refresh token, Plaid `access_token`, and Teller mTLS client private keys if enabled) are encrypted in `VaultService` with `AES-256-GCM` with AAD bound to `(connection_id, provider, owner_user_id)`.
- **OAuth 2.0 PKCE + Single-Use `state` (`SEC-16`)**: All OAuth flows enforce PKCE (`S256`), single-use 256-bit `state` bound to `authenticated_user_id` (TTL <= 10 min), exact `redirect_uri` validation, and server-side token exchange.
- **Post-DNS SSRF Protection (`SEC-17`)**: User-supplied bridge URLs (SimpleFIN Setup/Access URL) enforce `https://`, strict TLS verification, post-DNS IP filtering blocking loopback/RFC1918/link-local/metadata ranges (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`), and no credential forwarding across redirects.
- **Safe File Parsing & Export (`SEC-09`)**: OFX/QFX XML parsers disable external entities/DTDs (`defusedxml`), uploads cap at <= 10 MB, client filenames are ignored as paths, and CSV exports neutralize formula prefixes (`=`, `+`, `-`, `@`, `\t`, `\r`).
- **Pull-Only Local Sync & Clean Revocation (`SEC-19`, `SEC-20`, `SEC-21`)**: Zero inbound webhook endpoints are mounted in local mode; disconnecting revokes upstream tokens when supported and purges local ciphertext; only masked last-4 account identifiers are persisted.

### 2. Zero-Dev-Key & Low-Flakiness Hybrid Strategy (User `#70` Revision)
Per user preference (`#70`: *seamless onboarding, non-flaky connections, ideally $0/mo, no developer keys required*), we organize connectors into three clean, pluggable tiers behind `InstitutionConnector`:

1. **Tier A — $0/mo, Zero Developer Keys (Local-First Direct & Assisted Session Sync)**:
   - **`LocalSessionSyncAdapter` (Interactive Browser-Assisted Read-Only Sync — `SEC-15`, `TM-AGG-07`)**:
     - Instead of storing raw bank passwords or running fragile headless credential scrapers (which violate `SEC-15` and trigger bank lockouts), the user clicks **Connect** -> Fin opens an isolated local browser session on the host to the institution's real login page -> the user completes login + MFA **once** -> Fin captures and encrypts **only the read-only session cookies/storage state** in `VaultService` (`AES-256-GCM` + AAD) to pull read-only balances, holdings, and statement exports until the bank's session expires (surfacing a 1-click *"Refresh Session"* prompt).
     - **Mandatory Security Guardrails (`#77`)**: (1) **Zero plaintext Chromium profile/cookie files on disk** between syncs (extract cookies/tokens into `VaultService` `AES-256-GCM` + AAD and wipe the ephemeral browser dir immediately after sync); (2) **Strict `https://` institution domain allowlist** + **read-only actions only**; (3) **Immediate circuit breaker** on MFA challenge, CAPTCHA, or HTTP `403`/`429` (never retry-hammer bank logins).
     - **Honest Flakiness Assessment**: Works well for **Robinhood App** (web session), **Schwab**, and **Chase** when run from the user's residential Windows Server IP, but **remains medium-flakiness** on bot-hardened portals (**HealthEquity**, **my529**, **Vanguard**) where aggressive WAFs or per-login SMS MFA still force frequent re-auth.
   - **`FileImportAdapter` (CSV / OFX / QFX) & `ManualAdapter`** *(shipped in `v0.1.0`)*:
     - Guaranteed **$0, zero-flakiness** primary path for **my529** (CSV-only, daily SMS MFA) and **HealthEquity HSA** (chronic MFA loops), and universal fallback for **Robinhood Banking / Gold Card**.
2. **Tier B — $1.50/mo, Zero Developer Keys, Lowest Flakiness (`SimpleFINAdapter` — Recommended Upgrade for Banking)**:
   - **Important Distinction**: **SimpleFIN Bridge** (`bridge.simplefin.org`, **$1.50/mo** consumer subscription) requires **zero developer keys, zero LLC vetting, and zero API portal registration**. The user simply pastes a one-time consumer Setup Token.
   - Because SimpleFIN is backed by **MX**, it provides the **least flaky** automated sync for **Chase**, **Stanford FCU**, and **Schwab Checking** without maintaining fragile browser scrapers.
3. **Tier C — $0/mo, Optional Free Personal Developer Keys (Opt-In)**:
   - **`SnapTradeAdapter`** ($0 Personal/Build tier up to 5 brokerage connections for **Schwab**, **Robinhood App**, **Vanguard**), **`SchwabDirectAdapter`** ($0 Individual Developer OAuth + Level 1 Quotes), **`TellerAdapter`** ($0 mTLS up to 100 connections for **Chase**), and **`PlaidAdapter`** (BYOK) remain cleanly supported if the user ever chooses to supply personal keys.
4. **Decoupled Real-Time Market Quote Service (`MarketDataService`)**:
   - Separates **share/crypto quantity sync** (gentle 1–4x/day cadence to avoid bank/Vanguard MFA lockouts) from **real-time valuation** (`synced quantity × live market quotes` every 2–5 min during active dashboard sessions via public Yahoo/CoinGecko/Schwab feeds).

### 3. Reconciled 8-Institution Compatibility & Fallback Matrix (Gate 2 — `$0 / No-Dev-Key` Default)

| # | Priority Institution | Account Types | Tier A Primary (`$0`, Zero Dev Keys) | Tier B/C Non-Flaky Upgrade / Alt | Quirk & Circuit-Breaker Rules |
|---|---|---|---|---|---|
| 1 | **Stanford Federal Credit Union (Stanford FCU / SFCU)** | Checking, Savings, Loans, Credit Cards | **LocalSessionSync** *(headed login + OFX/CSV pull)* + **OFX/CSV** | **SimpleFIN Bridge** *($1.50/mo, zero dev keys)* | Credit union MFA may expire every 1–4 wks; smooth 1-click session refresh |
| 2 | **Robinhood Banking** *(Coastal Community Bank / Gold Card)* | Checking, HYSA, Cash Sweep, Gold Card | **CSV / Statement Import** + **LocalSessionSync** *(if web portal exposes)* | **Plaid (BYOK)** or **SimpleFIN** | Separate sub-connector/import profile from brokerage so Cash & Gold Card never silently drop |
| 3 | **Robinhood App** | Brokerage, IRA, Crypto | **LocalSessionSync** *(headed login + MFA -> encrypted session)* + **CSV** | **SnapTrade** *($0 personal dev key)* | 24h–7d session expiry on RH; 10-decimal fractional/crypto precision; `yfinance`/CoinGecko live quotes |
| 4 | **Charles Schwab** | Brokerage, IRA, Joint, Schwab Bank | **LocalSessionSync** *(headed login + CSV/positions pull)* + **OFX/CSV** | **SnapTrade** or **Schwab Direct ($0 dev key)**; **SimpleFIN** (Schwab Bank) | Akamai/bot protection blocks headless scraping — headed user-assisted login only |
| 5 | **Vanguard** | Brokerage, IRA, 401(k), Settlement (`VMFXX`) | **LocalSessionSync** *(<= 1–2x/day)* + **OFX/CSV** | **SnapTrade** *($0 dev key)* or **SimpleFIN** *(with back-date guard)* | **Back-date guard**: quarantine txns older than `earliest_trusted_sync_date - 14d`; 90-day re-auth alert |
| 6 | **my529** *(Utah 529)* | 529 Education Savings | **LocalSessionSync** *(CSV pull)* + **First-Class my529 CSV Importer** | Manual Snapshot | CSV-only export (no native OFX/QFX); daily SMS MFA makes background polling brittle |
| 7 | **HealthEquity** | HSA (Cash + Mutual Fund Investments) | **First-Class HealthEquity CSV Importer** + **LocalSessionSync** *(1x/day off-peak, max 1 retry)* | **SimpleFIN** *(opportunistic)* | Immediate circuit breaker on MFA challenge (no lockout loops); tracks cash + invested sub-buckets separately |
| 8 | **Chase** | Checking, Savings, Credit Cards | **LocalSessionSync** *(headed login + CSV/QFX pull)* + **OFX/CSV** | **SimpleFIN Bridge** *($1.50/mo, zero dev keys)* or **Teller ($0 mTLS)** | Tier-2 pending→posted matcher handles tip/auth deltas (`100%–130%`, `±5 business days`); Chase WAF blocks headless scraping |

### 4. Idempotent Sync, Deduplication & Quirk Protection
- **3-Tier Transaction Deduplication**:
  1. Exact `(account_id, external_tx_id)` upsert (Plaid `transaction_id`, SimpleFIN `id`, Teller `id`, OFX `FITID`).
  2. Pending→Posted reconciliation (`±5 business days`, exact amount + merchant similarity >= 0.7 OR restaurant/tip delta 100%–130% within 4 days; promotes in place preserving user category/notes; expires unmatched pending > 14 days).
  3. Ordinal CSV fingerprint: `SHA-256(account_id | posted_date | amount_minor | normalized_desc | daily_occurrence_ordinal)` — 100% idempotent re-imports without collapsing legitimate same-day repeat purchases.
- **Vanguard / SimpleFIN Back-Date Guard**: Newly arrived rows dated before `account.earliest_trusted_sync_date - 14 days` on an established connection are quarantined for user review instead of corrupting historical net worth.
- **SimpleFIN `cost_basis` Disambiguation**: Validates `cost_basis` against `shares * purchase_price` vs per-share `purchase_price` and explicitly labels ambiguous basis as `estimated_avg`.
- **Canonical Error Taxonomy**: `AUTH_EXPIRED`, `MFA_REQUIRED`, `CONSENT_EXPIRING_SOON`, `RATE_LIMITED`, `INSTITUTION_UNAVAILABLE`, `PARTIAL_DATA`, `PARSE_ERROR`, `NETWORK_ERROR` — preserving last-known-good balances/holdings and surfacing transparent freshness timestamps.

---

## Consequences

### Positive
- Eliminates Plaid LLC/OAuth compliance as a launch blocker while keeping Plaid cleanly supported as an opt-in BYOK adapter.
- Achieves realistic, low-cost (~$1.50–$3.00/mo) live coverage across major banks & brokerages AND day-1 v0.1 coverage for all 8 priority institutions via CSV/OFX/manual adapters.
- Decoupled market quote service delivers real-time portfolio net worth without triggering aggregator rate limits or bank MFA lockouts.
- New institutions or provider swaps follow `.agent/skills/add-institution-connector/SKILL.md` with zero domain/UI rewrites.

### Negative / Mitigations
- **Multiple provider adapters to maintain**: Mitigated by strict `InstitutionConnector` contract tests and golden fixtures per provider (`docs/qa/test-strategy.md`).
- **7-day Schwab Direct OAuth refresh cadence (if user chooses Schwab Direct over SnapTrade)**: Mitigated by Day-6 non-blocking UI banner and 1-click re-auth link.
