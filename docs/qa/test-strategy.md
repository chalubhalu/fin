# QA & Verification Strategy

**Owner:** QA & Verification Engineer (`qa`)  
**Status:** Phase 1 — Ready for Gate 1 Review  
**Scope:** Personal & Couple Portfolio, Net Worth, and Expense Tracker (`.`)  
**Test Ownership Boundaries:** `docs/qa/` and `tests/` (independent verification; defects are reported back to authors rather than editing `backend/` or `frontend/` directly).

---

## 1. Quality Philosophy & Test Pyramid

Because this is a personal and household financial system handling real account balances, investment holdings, tax-advantaged accounts (529/HSA/IRA), and private partner data, quality is governed by **four non-negotiable pillars**:

1. **Mathematical Exactness:** Zero floating-point drift, zero double-counting, and provable accounting identities across every view and rollup.
2. **Idempotent & Resilient Ingestion:** Syncing 1 time or 100 times—or recovering from MFA expiry, partial outages, or switching between CSV and aggregator feeds—must converge to the exact same canonical ledger.
3. **Security & Privacy by Verification:** Every P0 control defined by `@sec-eng` (encryption at rest, zero secret leakage, strict partner account isolation, localhost hardening) is backed by automated negative/adversarial tests.
4. **Visual Clarity & Trust:** Every release with UI changes undergoes full-window visual inspection across viewports, themes, stale-data states, and privacy-masking modes.

### Planned Independent Test Layout (`tests/`)

```text
tests/
├── invariants/        # Property-based & deterministic financial math, reconciliation, transfer netting, household dedup
├── connectors/        # Aggregator contract tests, Plaid Sandbox fixtures, MFA/error/retry/backoff simulations
├── parsers/           # Golden-file parser tests (CSV/OFX/QFX) for all 8 priority institutions
├── security/          # DB encryption inspection, log/git secret scanning, IDOR/partner isolation, CSP/CSRF/XSS tests
├── e2e/               # End-to-end API + UI browser flows (Playwright) & visual verification harness
└── fixtures/          # 100% synthetic/anonymized payloads, statements, and seeded ledgers (ZERO real PII/tokens)
```

---

## 2. Financial Accuracy & Reconciliation Invariants

All financial invariants below will be tested using both **deterministic golden scenarios** and **property-based testing** (randomized sequences of transactions, transfers, splits, price ticks, and sync replays).

### 2.1 Exact Arithmetic & Rounding Invariants

| Domain Quantity | Required Representation | Verification Rule |
| :--- | :--- | :--- |
| Currency amounts (balances, transactions, cashflow, fees, taxes) | Integer minor units (`int64` cents) OR fixed-scale `Decimal` | **Forbidden:** IEEE-754 binary `float`/`number` for monetary storage or summation. Test sums of `$0.10 + $0.20 == $0.30` and 10,000-row ledger rollups against exact integer-cent totals. |
| Security quantities (fractional shares, crypto, 529 units) | Arbitrary/high-precision `Decimal` (min 8 decimal places for crypto, 6+ for mutual funds/fractional equities) | Verify `0.00000001 BTC` and `0.123456` mutual fund share lots accumulate without truncation error. |
| Prices, NAVs, FX rates, cost basis | High-precision `Decimal` | Verify `market_value = round_half_even(quantity * price, 2)` (or explicitly documented rounding rule matching institution statements) and verify cent-level rounding remainder is tracked cleanly when summing positions. |

### 2.2 Net Worth Identity

For any user scope $S \in \{\text{Mine}, \text{Partner}, \text{Household}\}$ and point in time $t$:

$$\text{NetWorth}(S, t) \equiv \sum_{a \in \text{Assets}(S)} \text{Balance}(a, t) - \sum_{l \in \text{Liabilities}(S)} \text{LiabilityBalance}(l, t)$$

**Mandatory Test Cases:**
- **Sign Conventions:** Verify credit card balances (positive debt vs negative ledger representation), checking overdrafts (negative asset), brokerage margin debt, and pending credit card refunds produce exact net worth math without sign inversion.
- **Rollup Conservation:** `Sum(Account Cards by Category)` == `Total Assets` / `Total Liabilities` == `Headline Net Worth KPI` == `Latest Point on Net Worth Time-Series Chart` (exact to the cent).
- **Hidden / Closed / Manual Accounts:** Closed accounts with `$0.00` balance retain historical net-worth points on past dates without distorting current net worth; excluded/archived accounts behave consistently across KPIs and charts.
- **Historical Snapshot Consistency:** Recomputing historical net worth from snapshots + transaction deltas must not drift across timezone boundaries (UTC vs local date cutoffs).

### 2.3 Portfolio Market Value vs. Sum of Holdings

For any investment account $a$ (Robinhood Brokerage/IRA/Crypto, Schwab, Vanguard, my529, HealthEquity HSA Investment sleeve):

$$\text{AccountValue}(a) = \sum_{h \in \text{Holdings}(a)} (\text{qty}_h \times \text{price}_h) + \text{CashSweep}(a) + \text{UnsettledCash}(a) + \text{ReconciliationDelta}(a)$$

**Mandatory Test Cases:**
- **Exact Match:** When holdings prices and account balance come from the same snapshot, `ReconciliationDelta == $0.00`.
- **Stale Price / Timing Drift Handling:** When intraday quotes update faster than broker-reported total (or mutual funds/529s price at EOD NAV), verify `ReconciliationDelta` is surfaced explicitly (never silently dropped or faked as cash) and triggers a warning flag if `|ReconciliationDelta| > max($1.00, 0.5% of account value)`.
- **HSA Split Accounts (HealthEquity):** Verify Cash Balance + Investment Balance sum cleanly to Total HSA Value with zero double-counting of sweep transfers between the cash and investment sleeves.
- **Tax-Advantaged & Asset Allocation Conservation:** `Sum(Allocation Slices)` == `100.00%` (within documented 0.01% display rounding) and `Sum(Allocation Dollar Values)` == `Total Portfolio Value`.

### 2.4 Idempotent Transaction Sync & Deduplication

Sync operations MUST satisfy **strict idempotency**: $f(f(State, Batch), Batch) \equiv f(State, Batch)$.

**Mandatory Test Cases:**
- **Repeated Full & Incremental Syncs:** Replaying the same aggregator cursor batch or re-importing the exact same CSV/OFX file 3+ times produces 0 new transactions and identical balances.
- **Overlapping Lookback Windows:** Fetching `[Day 1..Day 30]` followed by `[Day 15..Day 45]` deduplicates Days 15–30 via deterministic composite keys (`institution_id + account_id + provider_tx_id` or fallback fingerprint hash for CSV/OFX).
- **Pending-to-Posted Transition:**
  - Exact match: Pending `$42.00` at "COFFEE SHOP" transitions to Posted `$42.00` with a new `provider_tx_id` and `pending_transaction_id` link -> 1 posted transaction, 0 orphaned pending rows.
  - Amount/date drift (restaurant tip, gas pre-auth `$1.00` -> `$54.32`, hotel hold): Pending row is superseded/removed cleanly without double-counting spend.
- **CSV-to-Aggregator Migration:** Importing historical CSV for an institution, then linking an aggregator with overlapping recent history must deduplicate or flag fuzzy collisions rather than silently doubling recent months' expenses.
- **User Edits Preservation:** Re-syncing an existing transaction MUST preserve user-assigned category, tags, notes, split lines, and transfer overrides.

### 2.5 Internal Transfer Netting (Cashflow & Expense Integrity)

Internal transfers between accounts within the active scope MUST NOT inflate income or expenses:

$$\text{NetCashflow}(S, \Delta t) = \text{ExternalIncome}(S, \Delta t) - \text{ExternalExpenses}(S, \Delta t), \quad \sum \text{MatchedInternalTransfers} \equiv 0$$

**Mandatory Test Cases:**
- **Credit Card Payments:** Checking `-$1,500.00` ("CHASE CREDIT CRD AUTOPAY") + Chase Card `+$1,500.00` ("Payment Thank You") -> paired as `transfer`, excluded from both Income and Expenses.
- **Investment & Savings Contributions:** SFCU/Chase Checking `-$2,000.00` -> Vanguard/Schwab/Robinhood/my529 `+$2,000.00` -> netted as transfer (increases invested assets, decreases cash, `$0` net worth impact, `$0` expense impact).
- **Robinhood Internal Legs:** Robinhood Bank <-> Robinhood Brokerage instant transfers net to `$0` in expenses and `$0` in net worth change (even during T+1 settlement windows).
- **Asymmetric Timing:** Leg A posts on Friday (`Day 0`), Leg B posts on Tuesday (`Day +4`, weekend/holiday gap) -> pair matcher reconciles within configurable settlement window (e.g., $\le 5$ business days).
- **Non-Transfer Lookalikes (Negative Tests):** Two identical `$50.00` charges at the same merchant or a `$50.00` purchase and an unrelated `$50.00` refund are NOT erroneously merged into a transfer unless criteria match (refunds reduce category spend, not transfer bucket).
- **Same-Account Splits & Partial Refunds:** Verify split transactions preserve `sum(splits) == parent.amount` exactly.

### 2.6 Couple / Household Shared-Account Deduplication

Let $A_M$ be Partner A's individual accounts, $A_P$ be Partner B's individual accounts, and $A_S$ be shared/joint accounts.

$$\text{NetWorth}(\text{Household}) \equiv \text{NetWorth}(A_M) + \text{NetWorth}(A_P) + \text{NetWorth}(A_S)$$

**Invariant:** Shared accounts MUST be counted **exactly once** in Household view, never twice.

**Mandatory Test Cases:**
- **Dual-Linked Joint Account:** Both Partner A and Partner B link their logins at Chase or SFCU, and both logins expose the same Joint Checking account (`****4321`). Verify canonical account linking (`merged_into_account_id` + `account_owners.split_bps` per `ADR-003`) prevents `2x` balance and `2x` transaction ingestion in Household view.
- **Scope Filtering Matrix (`ADR-003` v2):**
  - `Mine` view (as Partner A): sees ONLY Partner A's `individual` accounts ($A_M$); **Joint (`shared`) accounts are EXCLUDED from `Mine`** (no 50/50 split clutter); NEVER sees $A_P$.
  - `Partner` view (as Partner A): sees ONLY Partner B's `individual` accounts marked `household` (visible); **Joint (`shared`) accounts are EXCLUDED from `Partner`**; NEVER sees Partner B's `private` accounts.
  - `Household` view: sees $A_M \cup A_P^{\text{visible}} \cup A_S$ with zero double-counting of $A_S$.
  - **Default Visibility (`SEC-12` / `SEC-25`):** Newly created/imported accounts default to `visibility = 'household'` with explicit per-account `'private'` opt-out.
- **Inter-Partner Transfers:** Partner A sends `$1,200` to Partner B (or to Joint Checking) for rent:
  - In `Household` view: nets to `$0` internal transfer.
  - In `Mine` view (Partner A): reflects actual outflow from Partner A's personal cashflow according to approved household accounting rules.

---

## 3. Aggregator Mock & Sandbox Testing Plan

CI and automated test suites MUST run **100% deterministically with zero live bank credentials or real user tokens**. Live sandbox integration tests run on demand via isolated environment flags.

### 3.1 Provider-Agnostic Connector Contract Suite

Every connector implementation (Interactive Browser-Assisted Session Sync, optional SimpleFIN Bridge, CSV/OFX importers, and `yfinance`/CoinGecko market quote cache) must pass a shared `ConnectorContractTest` suite verifying:
1. Normalized account types (`checking`, `savings`, `credit`, `brokerage`, `ira`, `529`, `hsa`, `crypto`, `loan`).
2. Exact currency/Decimal parsing (`*_minor` integer cents + `*_decimal` strings; zero floats emitted from adapter layer).
3. Cursor/pagination completeness (multi-page responses concatenated without skips or duplicates).
4. Standardized error taxonomy mapping (`AUTH_EXPIRED`, `MFA_REQUIRED`, `CAPTCHA_CHALLENGE`, `CONSENT_EXPIRING`, `RATE_LIMITED`, `INSTITUTION_DOWN`, `SCHEMA_DRIFT`, `NETWORK_ERROR`).
5. Read-only scope verification (no transfer/payment initiation or trade execution endpoints invoked or requested).
6. **Browser-Assisted Session Sync Security (`SEC-15`, `TM-AGG-07`):** Zero plaintext Chromium profile/cookie files left on disk between syncs (session state encrypted via `VaultService` `AES-256-GCM` + AAD or ephemeral dir wiped immediately), strict `https://` institution domain allowlist, and immediate circuit breaker on MFA/CAPTCHA/403/429 (never retry-hammer bank logins).

### 3.2 Aggregator Mock & Sandbox Fixtures (Hybrid Stack + Plaid Sandbox)

Using deterministic HTTP mock fixtures (VCR/recorded sanitized responses for SimpleFIN, SnapTrade, Schwab Direct, and Teller) plus Plaid Sandbox (`sandbox` environment) for opt-in Plaid BYOK:

| Scenario | Mock / Sandbox Trigger | Expected System Behavior |
| :--- | :--- | :--- |
| Initial Link + Backfill | SimpleFIN/SnapTrade/Sandbox `investments` & `transactions` | Accounts, holdings, securities, and paginated syncs load cleanly; net worth and portfolio invariants pass. |
| Incremental Sync (`added`/`modified`/`removed`) | Multi-cursor / timestamped mock fixture | Added rows inserted, modified rows updated (preserving user categories), removed pending rows soft-deleted/reconciled, cursor advanced atomically only after DB commit. |
| MFA / Consent Expiration & Re-link | `ITEM_LOGIN_REQUIRED` / Day-6 Schwab 7-day OAuth / 90-day Vanguard `consent_expires_at` | Sync marks item `needs_reauth` or `consent_expiring`; existing balances/holdings preserved (NOT zeroed out); UI displays stale/re-auth banner; completing simulated re-link resumes sync with **zero duplicate accounts or transactions**. |
| Vanguard / SimpleFIN Back-Date Quarantine | Mock payload shifting historical posted dates or >threshold back-dated mutations | Back-date guard quarantines anomalous mutations for review rather than silently rewriting historical net worth/cashflow. |
| Institution Outage / Circuit Breaker | `INSTITUTION_DOWN` (e.g., HealthEquity MFA loop) or HTTP `503`/`429` | Exponential backoff respects `Retry-After`; circuit breaker isolates failing item; remaining institutions sync normally; dashboard displays partial-staleness warning. |
| Webhook Verification (v0.5+ only) | Valid vs tampered JWT/HMAC signature + stale timestamp (>5 min) | Local mode exposes 0 webhook routes; v0.5+ valid webhook triggers scoped pull sync; invalid signature or replay rejected with `401/403` and logged as security event. |
| Malformed / Drifted Payload | Missing security ticker, null price, unexpected currency code | Graceful quarantine/fallback with explicit warning; never crashes whole sync run or corrupts DB transaction. |

### 3.3 Golden Parser Test Matrix (8 Priority Institutions)

Even where an aggregator is primary, CSV/OFX/QFX fallback parsers MUST have golden-file regression tests using **synthetic, anonymized fixtures** in `tests/fixtures/parsers/` covering each institution's real-world format quirks:

| # | Priority Institution | Formats to Cover | Specific Golden-Test Edge Cases |
| :- | :--- | :--- | :--- |
| 1 | **Stanford Federal Credit Union (Stanford FCU / SFCU)** | OFX/QFX + CSV + Aggregator mock | Checking, savings, and credit card sign conventions; `<FITID>` deduplication; pending holds; joint account identifiers. |
| 2 | **Robinhood Bank** (Coastal Community Bank / Cash / Gold Card) | CSV / Statement export + Plaid BYOK mock | Instant transfers to/from Robinhood Brokerage, pending debit holds, interest/cashback credits, ATM fee reimbursements. |
| 3 | **Robinhood App** (Brokerage / IRA / Crypto) | CSV + SnapTrade mock | Fractional equity shares (6+ decimals), crypto quantities (8 decimals), DRIP dividend reinvestments, options expiration/assignment, Roth/Traditional IRA segregation, sweep cash. |
| 4 | **Charles Schwab** | CSV + SimpleFIN / SnapTrade / Schwab Direct mock | Multi-line header/footer summary noise, `$` and comma formatting, negative values in parentheses `($1,234.56)`, reinvest dividends, journal transfers between Schwab Checking & Brokerage. |
| 5 | **Vanguard** | Multi-section CSV + OFX + SimpleFIN / SnapTrade mock | Vanguard's infamous single-CSV dual-table format (Holdings section + blank line + Transactions section), VMFXX settlement fund treated as cash sweep (not double-counted), mutual fund EOD NAV pricing, back-date guard. |
| 6 | **my529** (Utah 529) | CSV-only (no native OFX/QFX) + Manual snapshot | Unitized investment options lacking standard Yahoo/CUSIP tickers (e.g., Customized Age-Based / Target Enrollment), quarterly admin fee deductions, contribution vs earnings separation, beneficiary metadata. |
| 7 | **HealthEquity** (HSA) | CSV / Statement export + Aggregator fallback | Split Cash vs Invested Mutual Fund balances, payroll pre-tax contributions, HSA reimbursement withdrawals vs cash-to-investment sweeps, aggressive MFA disconnect recovery. |
| 8 | **Chase** | CSV + OFX/QFX + Aggregator mock | Opposite sign conventions between Chase Checking CSV and Chase Credit Card CSV, `Transaction Date` vs `Post Date`, card payment transfer pairing, Chase Ultimate Rewards statement credits. |

**Fixture Hygiene Rule:** Every file committed under `tests/fixtures/` is audited to ensure 100% synthetic data (fake names like "Alice Example", fake account masks `0001`–`9999`, synthetic balances/dates). Zero real bank exports are ever permitted in git.

---

## 4. Security Verification Plan

QA independently validates all P0 security controls defined by `@sec-eng` ([threat-model.md](../security/threat-model.md) and [security-checklist.md](../security/security-checklist.md), controls `SEC-01`–`SEC-35`) through automated verification tests in `tests/security/`.

### 4.1 Security Control Verification Matrix (`SEC-01`–`SEC-35`)

| Security Area | Sec Controls | Target Phase | Automated & Manual Verification Checks | Pass Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **No Secrets or Financial DBs in Git** | `SEC-01` | v0.1+ | 1. Run `git check-ignore` on `.env`, `fin.db`, `fin.sqlite`, `chase.csv`, `stmt.ofx`, `key.pem`, `data/`, `backups/`.<br>2. Run `gitleaks` (or regex secret scanner) across full git diff/history before every release. | 0 tracked secret files, 0 real credentials, 0 leaked financial DB/export files. |
| **Encrypted Database & Key Management** | `SEC-02`, `SEC-03`, `SEC-12` | v0.1+ | 1. Seed DB with canary strings (`"CANARY_MERCHANT_991"`, `"CANARY_ACCT_882"`, `"CANARY_TOKEN_773"`).<br>2. Inspect raw `.db`/`.sqlite`/WAL/SHM bytes via `strings` & plain `sqlite3` CLI without key.<br>3. Verify `0700` data dir / `0600` DB file permissions (and Windows NTFS `icacls` / non-root Docker volume isolation on Windows Server), Argon2id params (>= 64 MiB, >= 3 iter), fail-closed on wrong passphrase, UUID PKs, default `visibility='household'` with `'private'` opt-out, and `audit_log` entries. | Zero canary substrings on disk; plain `sqlite3` fails; wrong passphrase fails closed; perms & default-household/private-opt-out schema verified. |
| **Localhost Hardening & Vault Session** | `SEC-04`, `SEC-05`, `SEC-06`, `SEC-07` | v0.1+ | 1. Verify bind strictly to `127.0.0.1` (`lsof -i`).<br>2. Send `Host: evil.com` / `Host: 127.0.0.1.evil.com` -> `403`.<br>3. Send cross-origin `Origin: https://evil.com` and mutating request without valid CSRF/`Sec-Fetch-Site` -> `403`.<br>4. Call `/api/accounts` before unlock, after Lock Vault, and after idle timeout -> `401`; assert `HttpOnly; SameSite=Strict` cookie, strict CSP, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`. | All unauthorized host/origin/CSRF/unauthenticated requests rejected; all required security headers present. |
| **Log Redaction, Browser Storage & XSS** | `SEC-08`, `SEC-10`, `SEC-18` | v0.1+ | 1. Inject canary secrets (`PLAID_SECRET`, `access-sandbox-CANARY-999`, SimpleFIN credentials, session cookie) into syncs & forced HTTP 500s -> scan stdout/stderr, log files, and error JSON.<br>2. Browser inspection of `localStorage`/`sessionStorage`/`document.cookie` after unlock & sync.<br>3. Inject `<script>window.__xss=1</script><img src=x onerror="window.__xss=2">` in merchant names, account labels, and memos. | Zero canary secrets in logs or API responses; zero tokens/balances in web storage; XSS payloads rendered inert as plain text. |
| **Safe CSV / OFX / QFX Parsing & Export** | `SEC-09` | v0.1+ | 1. Feed XXE/DTD payload in OFX XML -> verify external entity blocked without file read.<br>2. Upload >10 MB payload -> `413 Payload Too Large`.<br>3. Upload path-traversal filename (`../evil.csv`) -> safely ignored.<br>4. Export transaction memo `=CMD\|' /C calc'!A0` (and `+`, `-`, `@`, `\t`, `\r` prefixes) to CSV -> verify formula neutralization. | All parser abuse vectors rejected/neutralized safely. |
| **Supply Chain & Dependency Audit** | `SEC-11` | Every release | Run frozen-lockfile install check and dependency SCA (`pip-audit`, `npm audit --omit=dev` / `osv-scanner`). | Zero unmitigated Critical/High CVEs (any waiver requires `@sec-eng` + `@director` sign-off). |
| **Aggregator Token Envelope Encryption, Scopes & OAuth** | `SEC-13`, `SEC-14`, `SEC-15`, `SEC-16`, `SEC-19`, `SEC-20`, `SEC-21`, `SEC-22` | v0.2+ | 1. Assert tokens stored as AES-256-GCM ciphertext; mutate `connection_id` or `owner_user_id` -> verify AEAD AAD decryption failure.<br>2. Inspect outbound OAuth/Link payloads -> assert strictly read-only scopes (transfer/trade scopes rejected) and PKCE `S256` + single-use user-bound `state` (missing/replayed/cross-user `state` -> `400/403`).<br>3. Verify disconnect calls upstream revoke mock & purges local token; verify zero inbound webhook routes in local mode, masked-only account numbers, and sanitized `audit_log` entries. | Tokens tamper-evident & backend-only; OAuth/scope violations fail closed; revocation purges local material cleanly. |
| **Outbound SSRF Protection (SimpleFIN / Bridges)** | `SEC-17` | v0.2+ | Pass `http://...`, `https://127.0.0.1/...`, `https://10.0.0.1/...`, `https://169.254.169.254/...`, `https://[::1]/...`, and a redirect-to-localhost mock into connector URL ingestion. | 100% rejected post-DNS before outbound socket connect; credentials never forwarded across redirects. |
| **Partner Private-Account Isolation (IDOR / AuthZ)** | `SEC-23`, `SEC-24`, `SEC-25`, `SEC-26`, `SEC-27` | v0.4+ | Automated **Cross-User IDOR & Privacy Suite**:<br>1. Separate Partner A & B credentials/sessions with distinct `audit_log` `actor_user_id`.<br>2. Partner B probes `GET`/`PATCH`/`DELETE`/`EXPORT`/search on Partner A's `private` account, holdings, transactions, sync runs, and connections -> MUST return uniform `404` (zero existence leak).<br>3. Aggregate leakage test: Partner A Private=`$10k`, Joint/Shared=`$20k`, Partner B Private=`$50k` -> Partner A Household reports exact `$30k` (never `$80k`, never `$50k` double-counted) and Partner A `Mine` reports exact `$10k` (Joint excluded).<br>4. Owner-only mutation: Partner B `PATCH visibility="household"` on Partner A's private account -> rejected.<br>5. E2E Playwright Switch User / Lock Vault test: verify frontend query/state cache purged with zero flash of Partner A balances. | 100% of unauthorized private probes return `404`/`403`; exact `$0.00` aggregate leakage; Joint excluded from Mine/Partner; clean UI cache purge. |
| **Remote Access, Webhooks & Encrypted Restore** | `SEC-28`–`SEC-35` | v0.5 | 1. Verify **Windows Server + Tailscale Serve** perimeter (`tailscale serve` HTTPS TLS 1.3 -> `127.0.0.1:8420`, 0 public/LAN `0.0.0.0` ports, non-root Docker container without Docker socket mount, TLS 1.2+/1.3 + HSTS + `Secure` cookies, fail closed if misconfigured).<br>2. Verify WebAuthn/Passkey or Argon2id+MFA required (single-factor rejected), brute-force rate limit (`429` on 6th failure + `audit_log` alert), SHA-256-hashed opaque sessions + "Revoke All Sessions".<br>3. If webhooks enabled: verify cryptographic signature + `<= 5 min` `iat` window (tampered/expired -> `401/403`).<br>4. Inspect encrypted off-site backup artifact (unreadable without recovery key) AND execute full restore drill into clean env verifying exact net worth/holdings parity. | Zero unauthenticated remote/LAN access; brute-force/webhook tampering blocked; encrypted backup restores to exact cent parity. |

---

## 5. Visual UI Verification Plan

For all milestones containing UI deliverables (v0.1 onward), QA will perform structured visual verification using a real browser against a deterministically seeded local instance.

### 5.1 Inspection Matrix

- **Viewports:**
  - Desktop Primary: `1440x900`
  - Laptop Compact: `1280x800`
  - Tablet: `768x1024`
  - Mobile: `390x844`
- **Visual Modes:**
  - Light Theme & Dark Theme
  - **Privacy Mode ON & OFF (`⌘⇧P` / `Shift+P`)** (verify DOM-level `<SensitiveValue>` redaction—real amounts never written into DOM text/tooltips—across all dollar balances, net worth KPIs, chart axes/tooltips, and holdings values without layout shift)
- **Core UI States to Capture & Verify:**
  1. First-time local setup & vault unlock screen (including wrong-passphrase error state).
  2. Net Worth & Portfolio Command Center (KPIs, net worth time-series, asset allocation breakdown across brokerage/529/HSA/cash, holdings table).
  3. Account Linking & Sync Health Dashboard (connected status, last-synced timestamps, simulated MFA `Needs Re-auth` warning banner, stale-data indicator, CSV import wizard).
  4. Expense, Cashflow & Categorization Review (monthly trends, transfer-netted badges, pending vs posted distinction, split transaction UI).
  5. Couple / Household View Switcher (`Mine` / `Partner` / `Household` pill toggle verifying KPI numbers update accurately, shared account badges display cleanly, and private accounts are visibly distinguished/isolated).

### 5.2 Visual Quality & Accessibility Checklist

- **Financial Readability:** All monetary tables and KPIs use tabular numerals (`tabular-nums`), right-aligned numbers, consistent currency symbols, and zero wrapping/overlap on large figures (e.g., `$12,345,678.90` and `-$99,999.99`).
- **Color & Contrast:** WCAG AA contrast ($\ge 4.5:1$ normal text, $\ge 3:1$ large text/UI controls); gain/loss states pair color with explicit `+`/`-` signs or directional icons (never color alone).
- **Chart Comprehension:** Non-overlapping axis labels, crisp hover tooltips matching underlying ledger math to the cent, clean empty/loading/error states.
- **Runtime Cleanliness:** Zero browser console errors, zero uncaught promise rejections, zero failed network requests (outside intentionally simulated error tests), zero React hydration/key warnings.

### 5.3 Screenshot Artifact & Reporting Standard (Mandatory)

1. Save full-window PNG screenshots **exclusively** inside QA's conversation brain directory (never inside the repository root):
   ```text
   <artifact-dir>/screenshots/<release>-<view>-<viewport>.png
   ```
2. In every UI verification report and board update, list each captured screenshot on its own line using the exact required format:
   ```text
   Screenshot: <absolute path> | <what changed, max 10 words>
   ```
   *(Example: `Screenshot: <artifact-dir>/screenshots/v0.1-dashboard-1440x900.png | Initial net worth dashboard with privacy blur toggle`)*

---

## 6. Release Readiness Gate Criteria

No release may be cut or deployed by `@pgm` and `@tech-lead` until QA completes independent verification and `@director` grants formal approval.

### 6.1 Defect Severity Policy

| Severity | Definition | Release Impact |
| :--- | :--- | :--- |
| **P0 — Blocker** | Any financial math/reconciliation error ($\ge \$0.01$ unexplained drift), double-counting, data loss/corruption, unencrypted DB, secret leak, partner privacy/IDOR breach, or broken core flow. | **Automatic Gate FAIL.** Release blocked until fixed and re-verified. |
| **P1 — High** | Broken institution parser/connector for a priority institution, broken MFA re-auth recovery, severe UI overlap/unreadable chart, accessibility blocker, or missing stale-data warning. | **Gate FAIL** unless explicit documented waiver approved by `@director`. |
| **P2 — Medium** | Minor visual misalignment, non-critical edge-case UX friction, suboptimal error wording. | Allowed to ship if logged in `docs/program/scrum-tracker.md` for next milestone. |
| **P3 — Low** | Cosmetic polish or minor enhancement. | Tracked in backlog. |

### 6.2 Universal Release Gate Checklist (Pass/Fail)

Every release (`v0.1`, `v0.2`, `v0.3`, `v0.4`, `v0.5`, ...) MUST pass ALL applicable items below:

- [ ] **Build & Clean Environment:** Fresh install/startup from documented README steps succeeds cleanly with zero manual hacks.
- [ ] **Unit & Integration Suites:** 100% pass rate on backend, frontend, and independent `tests/` suites (zero skipped/flaky P0 tests).
- [ ] **Financial Invariants:** All property-based and golden-scenario math invariants pass (`Net Worth`, `Holdings Sum`, `Idempotency`, `Transfer Netting`, `Household Dedup`).
- [ ] **Security P0 Controls:** All milestone-scoped checks from Section 4 pass; `@sec-eng` confirms zero open P0 security findings; git diff/history secret scan is clean.
- [ ] **Visual UI Verification:** Full-window screenshots captured across required viewports/themes/privacy mode, inspected with zero P0/P1 defects, and reported with `Screenshot: <absolute path> | <summary>` lines.
- [ ] **Zero Open Blockers:** `0` open P0 defects and `0` unwaived P1 defects.
- [ ] **Documentation & Tracker Sync:** Release notes / architecture docs updated if interfaces changed; `@pgm` tracker reflects verified status.

### 6.3 Milestone-Specific Exit Gates

| Release | Additional Mandatory QA Verification Gates |
| :--- | :--- |
| **v0.1 — Foundation & Local Vault** | Encrypted local DB raw-byte inspection passes; vault lock/unlock/wrong-passphrase verified; localhost-only bind & CSRF/DNS-rebinding tests pass; manual account + exact decimal ledger math verified; initial UI screenshots inspected. |
| **v0.2 — Aggregator Sync & 8 Priority Institutions** | Connector contract suite passes; Plaid Sandbox / aggregator mock flows (including `ITEM_LOGIN_REQUIRED` MFA re-link & partial failure isolation) pass; golden CSV/OFX parsers pass for all 8 priority institutions; zero tokens in logs/API/browser storage. |
| **v0.3 — Portfolio, Net Worth & Expense Analytics** | Holdings-to-account-value reconciliation passes across equities, mutual funds, crypto, 529, and HSA; transfer netting verified across cross-institution pairs; historical net worth & cashflow charts match ledger totals to the cent; light/dark + privacy blur screenshots verified. |
| **v0.4 — Couple / Household Mode** | Cross-partner IDOR & aggregate-leakage authorization matrix passes 100%; dual-linked joint account deduplication verified (`Household == Mine + Partner + Shared_Once`); inter-partner transfer netting verified; Mine/Partner/Household UI switcher screenshots inspected. |
| **v0.5 — Secure Remote Access** | Remote access threat controls verified (TLS, Zero Trust/tunnel config, MFA/passkey auth, rate limiting, session revocation); zero unauthenticated endpoint exposure; security sign-off from `@sec-eng`. |

### 6.4 QA Sign-Off Workflow & Report Format

1. **Trigger:** `@tech-lead` / `@pgm` notifies `@qa` when a release candidate is feature-complete and passing author tests.
2. **Independent Verification:** `@qa` runs `tests/`, executes adversarial security probes, and conducts visual browser inspection (without modifying `backend/` or `frontend/`).
3. **Defect Loop:** Any defects are posted directly to the owning author (`@backend`, `@frontend`, or `@sec-eng`) with exact repro steps, expected vs. actual values, and severity. Authors fix; `@qa` re-verifies.
4. **Formal Sign-Off Post:** Once all gates pass (or any P1 waivers are escalated), `@qa` posts a concise release verdict to `@director`, `@tech-lead`, and `@pgm`:
   - **Verdict:** `PASS` or `FAIL` (with release version & commit SHA)
   - **Test Results:** Pass/fail counts across Invariants, Connectors/Parsers, Security, and E2E suites
   - **Visual Evidence:** `Screenshot: <absolute path> | <what changed, max 10 words>` lines
   - **Open Defects / Risks:** Explicit list (or `None`)
5. **Release Cut:** `@director` grants formal release approval -> `@tech-lead` & `@pgm` cut/tag the release and archive delivered items in `docs/program/scrum-tracker.md`.
