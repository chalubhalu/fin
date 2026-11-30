# Threat Model — Personal & Couple Finance Tracker

**Owner:** Security Engineer (`sec-eng`)  
**Status:** Phase 1 Draft (Gate 1 Review)  
**Scope:** Local-first deployment (v0.1–v0.4), live financial aggregators (v0.2+), couple/household multi-user privacy (v0.4+), and future remote access (v0.5+).  
**Priority Institutions Covered:** SFCU, Robinhood Bank, Robinhood App, Charles Schwab, Vanguard, my529, HealthEquity, Chase.

---

## 1. Security Philosophy & Non-Negotiable Invariants

This application aggregates high-value personal and household financial state across banking, credit cards, brokerage, HSA, and 529 accounts. It must obey five first-principles invariants:

1. **Strictly Read-Only Financial Telemetry:** The application MUST NEVER request, accept, or invoke money-movement, payment initiation, ACH transfer, or trade-execution permissions on any aggregator or institution API.
2. **Zero Raw Institution Credentials (Preferred) / Strictly Guarded Local Direct-Session Sync:** The application MUST NEVER transmit user bank credentials to any third party. Prefer aggregator OAuth/Link flows or interactive local browser-assisted session capture (where the user completes login + MFA in an isolated local browser and only short-lived read-only session cookies/tokens are encrypted in the vault). Any direct-integration or local session sync MUST enforce strict domain allowlists, zero plaintext Chromium cookie files on disk, and immediate MFA/CAPTCHA circuit breakers.
3. **Encrypted-at-Rest by Default:** Financial databases, aggregator tokens, and backups MUST be encrypted at rest from v0.1. Plaintext SQLite files or plaintext tokens on disk are a P0 release blocker.
4. **Deny-by-Default Authorization & Strict Isolation:** Every API endpoint and database query MUST authorize against the authenticated actor's identity and resource ownership (`private` vs `shared`). Client-supplied user IDs or filters are never trusted.
5. **Zero Secret or PII Leakage Across Boundaries:** Secrets, aggregator tokens, and sensitive financial payloads MUST NEVER appear in Git history, application logs, crash dumps, URL query strings, HTTP error responses, or browser `localStorage`/`sessionStorage`.

---

## 2. Asset Inventory & Data Classification

| Tier | Classification | Examples | Storage & Handling Requirements |
| :--- | :--- | :--- | :--- |
| **Tier 0** | **Crown Jewels (Secrets & Auth)** | Master KEK, DB encryption key, DEKs, Plaid `access_token`, SimpleFIN Access URL, SnapTrade `userSecret`, Schwab OAuth `refresh_token`, webhook signing secrets, session signing keys, WebAuthn credentials | KEK in OS Keychain / KMS (or Argon2id-derived from vault passphrase). Tokens envelope-encrypted at rest (AES-256-GCM with AAD). Decrypted strictly in backend memory during sync. Never sent to browser or logged. |
| **Tier 1** | **Sensitive Financial PII** | Account masks, balances, holdings, cost basis/tax lots, transaction histories (merchants, amounts, memos), net worth snapshots, uploaded CSV/OFX statements, household ownership mappings | Stored inside encrypted database (SQLCipher AES-256). `Cache-Control: no-store` on API responses. Excluded from logs and unencrypted backups. |
| **Tier 2** | **Operational Metadata** | Sync timestamps, institution connection status (`healthy`/`needs_reauth`), category rules, audit logs, UI theme/privacy preferences | Stored in encrypted DB (non-secret operational flags may appear in structured logs without PII/balances). |
| **Tier 3** | **Public Reference Data** | Ticker symbols, public security prices, ETF/fund metadata, FX rates | Integrity-validated on ingest; safe to cache locally. |

---

## 3. Trust Boundaries & Attack Surface

```mermaid
flowchart LR
    subgraph TB6["TB6: Dev & Supply Chain"]
        Git["Git Repo"]
        Deps["npm / PyPI / Crates"]
    end

    subgraph TB1["TB1: Local Host OS"]
        Keychain["OS Keychain / Secret Service"]
        EncDB[("Encrypted DB + Vault")]
        Files["Local CSV / OFX Imports"]
    end

    subgraph TB2["TB2: Local App Boundary (127.0.0.1)"]
        Browser["Browser SPA (User A / User B)"]
        Backend["Backend API + Sync Engine"]
    end

    subgraph TB4["TB4: Household AuthZ"]
        PrivA["Partner A Private"]
        Shared["Shared Household"]
        PrivB["Partner B Private"]
    end

    subgraph TB3["TB3: External Services (TLS 1.3)"]
        Agg["Aggregators (Plaid / SimpleFIN / SnapTrade / Schwab OAuth)"]
        Mkt["Market Data APIs"]
    end

    subgraph TB5["TB5: Future Remote Perimeter (v0.5+)"]
        ZT["Zero-Trust Overlay (Tailscale / Cloudflare Access)"]
        RemoteDev["Remote Mobile / Laptop"]
    end

    RemoteDev -->|"mTLS / WireGuard + Passkey"| ZT
    ZT -->|"Authenticated Tunnel"| Backend
    Browser <-->|"HTTP-only Cookie + CSRF + Strict Host/CORS"| Backend
    Backend -->|"KEK Retrieval"| Keychain
    Backend <-->|"Encrypted I/O"| EncDB
    Backend -->|"Safe Parser"| Files
    Backend -->|"Server-Side AuthZ"| TB4
    Backend -->|"Outbound TLS + Read-Only OAuth/Tokens"| Agg
    Backend -->|"Outbound TLS"| Mkt
    Deps -.->|"Build / Runtime"| Backend
    Deps -.->|"Build"| Browser
```

**Primary Attack Surfaces:**
1. **Local Host & Filesystem:** Laptop theft, Time Machine / cloud folder sync (iCloud/Dropbox) copying plaintext DBs, local malware reading `.env` or plaintext SQLite, accidental `git push`.
2. **Localhost Web Interface:** Malicious websites open in the same browser attempting CSRF, CORS data theft, or DNS rebinding against `127.0.0.1:<port>`.
3. **Browser DOM & Client Runtime:** XSS via unsanitized transaction descriptions/merchant names or compromised frontend packages; shoulder-surfing balances.
4. **Outbound Aggregator & File Ingestion:** Compromised aggregator tokens, OAuth redirect hijacking, SSRF via user-supplied SimpleFIN URLs, XXE/CSV formula injection via manual institution exports.
5. **Multi-User / Couple Context:** Partner A querying Partner B's private account IDs, side-channel leakage through combined net worth aggregates, shared laptop session bleed.
6. **Future Remote Access:** Internet scanners, credential stuffing, session hijacking, forged webhooks, unencrypted off-site backups.

---

## 4. STRIDE Threat Analysis

Severity scale: **Critical** (immediate compromise of Tier 0/1 data or financial integrity), **High** (significant unauthorized access or privilege escalation), **Medium** (conditional or bounded exposure), **Low** (hardening/defense-in-depth).

### Domain A: Local Deployment & Developer Environment Threats

| ID | Threat & STRIDE | Severity | Attack Vector | Concrete Mitigations |
| :--- | :--- | :--- | :--- | :--- |
| **TM-LOC-01** | **Disk Theft / Unencrypted Backup Exfiltration** *(Information Disclosure)* | **Critical** | Stolen laptop, unlocked macOS account, or iCloud/Time Machine/Dropbox syncing a plaintext `.sqlite` database or unencrypted JSON export. | 1. Encrypt DB at rest via **SQLCipher (AES-256-CBC + HMAC-SHA512)** or equivalent full-DB encryption from v0.1.<br>2. Store Master KEK strictly in **OS Keychain** (macOS Keychain / Linux Secret Service) or derive via **Argon2id** from user vault passphrase—never write raw key next to DB.<br>3. Store DB under `~/.local/share/<app>/` or OS app-data dir (outside cloud-synced Desktop/Documents folders) with `0700` dir / `0600` file perms.<br>4. Encrypt all backups (`age` or SQLCipher re-keyed backup). |
| **TM-LOC-02** | **Plaintext Secrets & Token Sprawl** *(Information Disclosure)* | **Critical** | Aggregator secrets (`PLAID_SECRET`, `access_token`, SimpleFIN URLs) saved in `.env`, shell history, swap files, or crash core dumps. | 1. Live aggregator tokens MUST be stored exclusively in the encrypted vault/DB (envelope-encrypted) or OS Keychain—never in `.env` files.<br>2. `.env` permitted only for non-production sandbox config and strictly gitignored.<br>3. Disable core dumps in runtime config (`RLIMIT_CORE=0`); enforce `0600` permissions on any config files. |
| **TM-LOC-03** | **Localhost CSRF, Cross-Origin Access & DNS Rebinding** *(Spoofing, Tampering, Information Disclosure)* | **High** | A malicious webpage open in the user's browser sends `fetch('http://127.0.0.1:8000/api/...')` or uses DNS rebinding (`evil.com` resolves to `127.0.0.1`) to bypass Same-Origin Policy and exfiltrate financial data or trigger state changes. | 1. Bind backend strictly to `127.0.0.1` (never `0.0.0.0` in local mode).<br>2. **Strict `Host` header allowlist middleware** accepting ONLY `127.0.0.1:<port>` and `localhost:<port>`—reject all others with `403` (completely neutralizes DNS rebinding).<br>3. **Strict CORS** allowing only the exact local frontend origin (never `*` with credentials).<br>4. Require authenticated vault session even on localhost (`HttpOnly`, `SameSite=Strict` cookie + CSRF token or `Sec-Fetch-Site: same-origin` validation on mutating requests). |
| **TM-LOC-04** | **Supply Chain Compromise (Malicious npm / PyPI Packages)** *(Tampering, Information Disclosure)* | **High** | Compromised transitive dependency or typosquatted package runs `postinstall` script or runtime code to read OS Keychain, `.env`, or DB files and exfiltrate them. | 1. Pin exact versions with committed lockfiles (`package-lock.json` / `pnpm-lock.yaml` / `uv.lock`) and verify integrity hashes in CI.<br>2. Minimize dependency footprint; prefer vetted standard/major libraries.<br>3. Run automated SCA (`npm audit`, `pip-audit`, `osv-scanner`) on every PR and before release cuts.<br>4. Keep all aggregator SDKs and secrets strictly server-side; never pass secrets into frontend build env (`VITE_*` / `NEXT_PUBLIC_*`). |
| **TM-LOC-05** | **Accidental Git Commits of Secrets, DBs, or Raw Statements** *(Information Disclosure)* | **Critical** | Developer or agent commits `.env`, `fin.db`, `chase_export.csv`, `schwab.ofx`, or debug logs containing live balances/tokens to Git or a remote repo. | 1. Hardened root `.gitignore` blocking `.env*`, `*.db`, `*.sqlite*`, `*.sqlcipher`, `*.csv`, `*.ofx`, `*.qfx`, `*.pem`, `*.key`, `data/`, `backups/`, `secrets/`.<br>2. Mandatory pre-commit secret scanner (`gitleaks`) + GitHub/CI secret-scanning gate.<br>3. Tests and fixtures MUST use synthetic/fictional data only—never real user statements. |
| **TM-LOC-06** | **Log, Error Trace, URL, & Browser Storage Leakage** *(Information Disclosure)* | **High** | Structured logs, exception stack traces, HTTP access logs, or browser `localStorage` persist bearer tokens, SimpleFIN credentials, account numbers, or raw API payloads. | 1. Centralized log-redaction filter scrubbing sensitive keys (`*token*`, `*secret*`, `*password*`, `*key*`, `authorization`, `cookie`, `account_number`, SimpleFIN `https://user:pass@...` URLs) before output.<br>2. Return generic error messages + opaque correlation IDs to clients; never return raw stack traces or upstream aggregator error bodies verbatim.<br>3. Never transmit tokens or PII in URL query strings.<br>4. Store **zero** auth tokens or financial data in `localStorage`/`sessionStorage`; set `Cache-Control: no-store` on all `/api/*` financial responses. |
| **TM-LOC-07** | **Malicious / Crafted CSV, OFX, QFX Import Payloads** *(Tampering, DoS, Information Disclosure)* | **Medium** | Malformed OFX v2 XML triggers XXE (local file read or SSRF); oversized file causes OOM; exported CSV cells starting with `=`, `+`, `-`, `@` execute formulas when opened in Excel/Sheets. | 1. Parse OFX/QFX XML with external entities, DTDs, and network resolution **explicitly disabled** (e.g., `defusedxml` in Python or safe non-DTD XML parser in TS).<br>2. Enforce strict upload size cap (e.g., 10 MB), row limits, and memory-bounded streaming.<br>3. Never construct filesystem paths from uploaded filenames (process in-memory or UUID temp file deleted immediately).<br>4. Neutralize CSV formula injection on any user export by prefixing leading `=`, `+`, `-`, `@`, `\t`, `\r` with `'`. |
| **TM-LOC-08** | **XSS & Client-Side Exfiltration / Shoulder Surfing** *(Tampering, Information Disclosure)* | **High** | Malicious merchant name or transaction memo (e.g., `<img src=x onerror=...>`) executes JS in the dashboard and exfiltrates all visible balances/transactions; or onlooker views net worth on screen. | 1. Strict **Content-Security-Policy (CSP)**: `default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'` (allow explicit Plaid Link origins ONLY when Plaid Link is active).<br>2. Zero `dangerouslySetInnerHTML` / raw HTML rendering on financial strings.<br>3. `HttpOnly` session cookies prevent JS token theft even under partial XSS.<br>4. Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.<br>5. UI Privacy Blur toggle masks balances/holdings without altering underlying data. |

---

### Domain B: Financial Aggregator & Institution Threats

| ID | Threat & STRIDE | Severity | Attack Vector | Concrete Mitigations |
| :--- | :--- | :--- | :--- | :--- |
| **TM-AGG-01** | **Aggregator Access / Refresh Token Theft** *(Information Disclosure, Spoofing)* | **Critical** | Attacker with read access to DB backups or API responses extracts a long-lived Plaid `access_token`, SimpleFIN Access URL (which embeds basic auth credentials), SnapTrade `userSecret`, or Schwab OAuth `refresh_token`, enabling ongoing unauthorized reads of user bank/brokerage data. | 1. **Envelope encryption** on top of DB encryption: encrypt every aggregator token with **AES-256-GCM** using a dedicated credential DEK wrapped by the Master KEK, with **Associated Authenticated Data (AAD)** binding `(connection_id, provider, owner_user_id)` to prevent token-swapping across rows/users.<br>2. Decrypt tokens strictly in-memory inside the backend connector service immediately before outbound API calls.<br>3. Separate DB model from API response DTOs so token fields are structurally impossible to serialize to frontend responses. |
| **TM-AGG-02** | **OAuth / Link Flow Hijacking (CSRF / Code Interception)** *(Spoofing, Elevation of Privilege)* | **High** | Attacker tricks user into completing an OAuth link bound to attacker's session (login/link CSRF), or intercepts authorization code via weak `redirect_uri`. | 1. Enforce **OAuth 2.0 Authorization Code + PKCE (`S256`)** wherever supported (e.g., Schwab direct OAuth).<br>2. Generate cryptographically random (256-bit) single-use `state` parameter stored server-side bound to `authenticated_user_id` with <=10-minute TTL.<br>3. Validate exact registered `redirect_uri` (no wildcards/open redirects).<br>4. For Plaid: create short-lived single-use `link_token` server-side; exchange `public_token` -> `access_token` strictly server-side. |
| **TM-AGG-03** | **Over-Privileged Scopes (Money Movement / Trading)** *(Elevation of Privilege, Tampering)* | **Critical** | Misconfigured aggregator onboarding requests `transfer`, `payment_initiation`, `auth` (full routing/account numbers), or brokerage order-execution permissions—turning a read-only tracker breach into direct financial theft. | 1. Hard-code a **read-only scope allowlist** per connector (`transactions`, `investments`, `liabilities`, `balance`).<br>2. Explicitly ban `transfer`, `payment_initiation`, `trade`, `order_execution`, and unnecessary `auth` scopes in code and automated tests.<br>3. For brokerage connectors (SnapTrade / Schwab), enforce read-only connection flags (`connectionType: "read"` or equivalent) and verify in onboarding tests. |
| **TM-AGG-04** | **Forged or Replayed Aggregator Webhooks** *(Spoofing, Tampering, DoS)* | **High** | If inbound webhooks are exposed remotely, attacker sends spoofed `SYNC_UPDATES_AVAILABLE` or `ITEM_LOGIN_REQUIRED` webhooks to trigger sync floods, DoS, or state corruption. | 1. **Local-first v0.1–v0.4 architecture: NO inbound webhooks.** Use scheduled/manual outbound pull sync only—eliminates inbound attack surface completely.<br>2. If webhooks are enabled in v0.5+ remote mode: mandatory cryptographic signature verification (for Plaid: verify `Plaid-Verification` JWT ES256 signature via cached `/webhook_verification_key/get`, constant-time verify `request_body_sha256`, enforce `iat` <= 5 min replay window).<br>3. Treat webhooks strictly as **hints**—never ingest balances/transactions directly from webhook bodies; always fetch authoritative state via authenticated outbound API call. |
| **TM-AGG-05** | **Third-Party Aggregator Compromise / Corrupt Upstream Data** *(Information Disclosure, Tampering)* | **High** | An aggregator suffers a breach or returns corrupted/poisoned holdings or balances, or an institution revokes access unexpectedly. | 1. Prioritize OAuth-native connections (Chase, Schwab, Robinhood, Vanguard where available) over credential-based screen-scrapers.<br>2. Minimize stored institutional PII: store masked account identifiers (`****1234`), not raw full account/routing numbers.<br>3. Provide one-click **per-connection revocation** (calls upstream `item/remove` / OAuth revoke AND cryptographically purges local token).<br>4. Enforce reconciliation sanity checks (idempotent transaction deduplication, decimal precision, anomaly warnings on sudden balance drops/spikes) before mutating historical snapshots. |
| **TM-AGG-06** | **Outbound SSRF via User-Supplied Aggregator URLs** *(Information Disclosure, Tampering)* | **High** | SimpleFIN uses a user-pasted Setup Token (base64 claim URL) that returns an Access URL. A malicious or tampered token could point to `http://127.0.0.1:...`, `http://169.254.169.254/latest/meta-data/`, or internal LAN hosts. | 1. Enforce `https://` only with strict TLS certificate verification (never `verify=False`).<br>2. Resolve DNS prior to connecting and **block all private, loopback, link-local, multicast, and metadata IP ranges** (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1`, `fc00::/7`, `fe80::/10`)—and re-validate on every redirect (or disable automatic redirects when sending credentials).<br>3. Optionally maintain a strict domain allowlist for known SimpleFIN bridge hosts (`beta-bridge.simplefin.org`, etc.) with explicit user confirmation for custom self-hosted bridges. |

---

| **TM-AGG-07** | **Local Direct-Session / Browser-Assisted Sync Risks** *(Information Disclosure, Account Lockout, Tampering)* | **High** | If `$0` direct/browser-assisted sync is used: (a) plaintext Chromium `Cookies`/session files remain on disk after login; (b) aggressive automated polling triggers bank bot-detection (Akamai/Cloudflare) and locks out the user's real bank account; (c) browser script navigates to unintended external URLs. | 1. **Session Capture over Raw Passwords:** Prefer interactive user login in an isolated browser profile; extract read-only session cookies/tokens into `VaultService` (`AES-256-GCM` + AAD) and **immediately purge** plaintext browser profile/cookie artifacts from disk.<br>2. **Strict Domain Allowlist:** Browser/HTTP sync may only contact exact allowlisted `https://` institution domains.<br>3. **Lockout Circuit Breaker:** Enforce conservative sync cadence + immediate stop on MFA challenge, CAPTCHA, or HTTP 403/429 (never retry-hammer a bank login). |

### Domain C: Couple / Household Authorization & Privacy Threats

| ID | Threat & STRIDE | Severity | Attack Vector | Concrete Mitigations |
| :--- | :--- | :--- | :--- | :--- |
| **TM-HH-01** | **Horizontal Privilege Escalation / IDOR** *(Information Disclosure, Elevation of Privilege)* | **Critical** | Partner A calls `GET /api/accounts/<partner_b_account_id>/transactions` or guesses sequential integer IDs to view Partner B's private brokerage, credit card, or HSA data. | 1. Use non-enumerable UUIDs (UUIDv4/UUIDv7) for all resource IDs.<br>2. Enforce **mandatory repository-level authorization**: every query takes `actor_user_id` and filters `WHERE owner_user_id = :actor_id OR (household_id = :actor_hh_id AND visibility = 'shared')`.<br>3. Never trust client-passed `user_id` or `owner_id` parameters; derive actor strictly from authenticated session.<br>4. Return uniform `404 Not Found` (not `403` revealing existence) for private resources belonging to another user. |
| **TM-HH-02** | **Aggregate / Side-Channel Leakage of Private Accounts** *(Information Disclosure)* | **High** | Partner A views "Combined Household Net Worth" and subtracts their own + shared accounts to infer Partner B's private balances, or a buggy aggregation query silently includes Partner B's private accounts in Partner A's dashboard. | 1. Define strict visibility semantics:<br>   - **`household` (user-selected default for newly added accounts):** Explicitly visible to all household members and counted **once** in Combined Household views (joint `shared` accounts are excluded from individual `Mine`/`Partner` views).<br>   - **`private` (per-account opt-out):** Visible ONLY to `owner_user_id`. Strictly excluded from Partner's views AND from Partner's "Combined Household" aggregates.<br>2. Never silently include a partner's `private` accounts in another user's totals. |
| **TM-HH-03** | **Unauthorized Visibility Escalation or Connection Tampering** *(Tampering, Elevation of Privilege)* | **High** | Partner B attempts to flip Partner A's private account to `shared`, trigger credential re-link, or delete Partner A's aggregator connection. | 1. **Owner-only mutations:** Only `owner_user_id` may modify `visibility` (`private` <-> `shared`), rotate/revoke aggregator connections, or delete an account.<br>2. For `shared` accounts, partner receives read + optional collaborative tagging/categorization rights, never credential/connection ownership. |
| **TM-HH-04** | **Unlogged Sensitive Actions / Repudiation** *(Repudiation)* | **Medium** | Disputes or silent tampering around when an account was shared/unshared, when manual balance overrides occurred, or when data was exported. | 1. Append-only `audit_log` table capturing: `event_id`, `timestamp_utc`, `actor_user_id`, `action`, `resource_type`, `resource_id`, `metadata_json` (sanitized, zero secrets), `source_ip`.<br>2. Log all auth events, vault unlock/lock, visibility changes, aggregator connect/disconnect, manual balance edits, CSV exports, and remote session revocations. |
| **TM-HH-05** | **Shared-Device Session Bleed** *(Spoofing, Information Disclosure)* | **Medium** | On a shared home laptop, Partner A walks away with the vault unlocked; Partner B opens the browser tab and sees Partner A's private accounts. | 1. Enforce idle auto-lock (default 15 minutes, configurable 5–60 min) that invalidates the server-side session.<br>2. Provide a prominent one-click **"Lock Vault" / "Switch User"** control in the top navigation bar.<br>3. Clear in-memory client query caches (React Query / Zustand / etc.) completely upon lock or user switch. |

---

### Domain D: Future Remote Access Threats (v0.5+)

| ID | Threat & STRIDE | Severity | Attack Vector | Concrete Mitigations |
| :--- | :--- | :--- | :--- | :--- |
| **TM-REM-01** | **Public Internet Exposure & Windows Server Co-Hosted Services** *(Elevation of Privilege, Tampering, DoS)* | **Critical** | Exposing the self-hosted finance app directly on public TCP 443 via router port forwarding subjects it to automated scanners and credential stuffing; or co-hosted services on Windows Server (Plex, Home Assistant, SMB shares) access plaintext DB/cookie files if NTFS ACLs are loose. | 1. **Locked Primary Path — Tailscale Serve (WireGuard Tailnet):** App remains bound strictly to `127.0.0.1:8420` behind `tailscale serve` (automatic HTTPS TLS 1.3 over MagicDNS). Zero public ports open and zero LAN `0.0.0.0` exposure.<br>2. **Windows Server Host Hardening:** Isolate Fin in its own Docker container (non-root, `cap_drop: ALL`, no Docker socket mount) or dedicated Windows service account with strict NTFS ACLs (`icacls` denying other local users/SMB shares; note POSIX `chmod 0600` is insufficient on Windows NTFS).<br>3. **Prohibited:** Raw public port-forwarding or exposing `0.0.0.0` on LAN without Tailscale/Zero-Trust perimeter. |
| **TM-REM-02** | **Credential Stuffing, Brute Force & Phishing** *(Spoofing)* | **Critical** | Attacker guesses or phishes remote login password to access full household financial history. | 1. **Phishing-resistant WebAuthn / Passkeys (FIDO2)** as primary remote authentication.<br>2. If password fallback is supported: **Argon2id** hashing (memory >= 64 MiB, iterations >= 3, parallelism >= 1) + mandatory **TOTP or WebAuthn MFA**.<br>3. Per-IP and per-account rate limiting with exponential backoff (e.g., max 5 failed attempts / 15 min) + audit alert. |
| **TM-REM-03** | **Transport Interception / Downgrade** *(Information Disclosure, Tampering)* | **High** | Unencrypted HTTP or weak TLS ciphers expose session cookies and financial payloads on coffee-shop Wi-Fi. | 1. Enforce **TLS 1.3** (minimum TLS 1.2 with AEAD ciphers only).<br>2. Set `Strict-Transport-Security: max-age=31536000; includeSubDomains`.<br>3. Automatically enable `Secure` cookie flag in remote mode; fail startup if remote mode is configured without TLS/trusted-proxy termination. |
| **TM-REM-04** | **Session Hijacking & Fixation** *(Spoofing)* | **High** | Stolen session cookie remains valid indefinitely or is not rotated across privilege boundaries. | 1. Opaque cryptographically random session tokens (>= 256 bits) stored **SHA-256 hashed** in DB (so DB read cannot replay active sessions).<br>2. Cookie flags: `HttpOnly; SameSite=Strict; Secure` (remote).<br>3. Rotate session ID on login, MFA step-up, and vault unlock.<br>4. Enforce both idle timeout (15–30 min) and absolute max lifetime (24h); provide "Active Sessions" UI with "Revoke All". |
| **TM-REM-05** | **Remote Host / Cloud Backup Compromise** *(Information Disclosure, Tampering)* | **High** | Remote VPS/home server or cloud backup bucket (S3/B2/iCloud) is compromised, exposing full database and keys together. | 1. Never store DB backup and backup decryption key in the same cloud account or host.<br>2. Client-side encrypt backups before upload (`age` with offline recovery key stored in couple's password manager).<br>3. Run app as unprivileged non-root OS user/container with minimal capabilities (`cap_drop: ALL`, `no-new-privileges`, read-only rootfs where possible). |

---

## 5. Priority Institution Security Risk Matrix

Specific security considerations for the 8 target institutions (to be aligned with `@backend`'s aggregator compatibility findings):

| Institution | Typical Auth / Access Pattern | Primary Security Risks | Required Security Controls |
| :--- | :--- | :--- | :--- |
| **Chase** | OAuth 2.0 (Plaid / Aggregator Open Banking) | Over-broad product requests (`auth` exposing full account/routing numbers when only `transactions`/`balance` needed). | Request strictly read-only `transactions`/`balance`; store masked account numbers only. |
| **Charles Schwab** | OAuth 2.0 (Direct Schwab Developer API / SnapTrade / Plaid) | **Trading scope risk** if brokerage API grants order placement; 7-day OAuth refresh token expiry causing frequent re-auth UX. | Enforce strictly read-only account/position scopes (never trade/order endpoints); clean PKCE OAuth re-auth flow; encrypt refresh tokens with AAD. |
| **Robinhood App** | OAuth / Aggregator (Plaid Investments / SnapTrade) | Brokerage + crypto + IRA holdings; risk of trade-capable scopes on SnapTrade if misconfigured; frequent MFA prompts. | Explicitly enforce read-only mode on brokerage connector; never cache MFA codes or credentials. |
| **Robinhood Bank** | Newer banking/cash product; potential aggregator gaps | May lag behind Robinhood brokerage in OAuth support; temptation to fall back to credential scraping or unofficial APIs. | **Reject unofficial/reverse-engineered login scrapers.** Use official OAuth aggregator when available, else safe CSV/OFX import fallback. |
| **Vanguard** | OAuth / Plaid Investments / SimpleFIN / OFX-CSV | Historically stricter aggregator throttling & occasional MFA drops; high-value retirement holdings. | Prefer OAuth/Plaid or SimpleFIN bridge; never store Vanguard credentials; safe CSV/OFX parser for fallback. |
| **SFCU (Stanford Federal Credit Union, `sfcu.org`)** | Credit union; varies between OAuth and aggregator credential-link (Plaid/SimpleFIN) | Credit unions may use non-OAuth aggregator flows or periodic MFA re-verification; risk of brittle credential handling if not delegated cleanly. | Delegate linking strictly inside aggregator's hosted UI (Plaid Link / SimpleFIN Bridge)—never collect Stanford FCU credentials in our app; support safe CSV/OFX fallback. |
| **my529 (Utah 529)** | Frequently unsupported or flaky on Plaid/SimpleFIN | High risk of resorting to brittle headless-browser scraping with stored passwords. | **Forbid stored-password scraping.** Support safe CSV/OFX statement import or manual holdings/balance reconciliation with full audit logging. |
| **HealthEquity (HSA)** | Often flaky MFA / inconsistent aggregator support | Contains health-linked financial metadata (HSA contributions/reimbursements—high privacy sensitivity) + frequent aggregator disconnects. | Treat HSA transactions as sensitive Tier 1 PII (strict private default); never store credentials; provide safe CSV import fallback. |

---

## 6. Architectural Decisions Requiring Security Alignment (Gate 1)

`@sec-eng` will verify the following items against `@tech-lead`'s ADRs and `@backend`/`@frontend` plans before Gate 1 sign-off:

1. **Database Encryption Strategy:** Confirm SQLCipher (or equivalent full-DB encryption) + OS Keychain/Argon2id KEK design—reject plaintext SQLite in v0.1.
2. **Envelope Encryption for Aggregator Tokens:** Confirm dedicated `AES-256-GCM` token encryption layer with AAD binding (`connection_id`, `provider`, `owner_user_id`).
3. **Localhost Hardening:** Confirm `127.0.0.1` bind, `Host` header allowlist (DNS rebinding protection), strict CORS, and `HttpOnly; SameSite=Strict` session cookies with vault unlock.
4. **No Inbound Webhooks in v0.1–v0.4:** Confirm local-first sync relies strictly on outbound pull/polling.
5. **No Unofficial Credential Scrapers:** Confirm fallback for unsupported institutions (e.g., my529, HealthEquity, Robinhood Bank) is safe CSV/OFX/manual import—never storing user bank passwords.
6. **Multi-User Schema from Day 1:** Confirm `users`, `households`, `accounts.owner_user_id`, `accounts.visibility` (default `private`), and `audit_log` exist in the initial schema so v0.4 couple mode requires zero risky retrofits.
7. **Remote Access Architecture:** Confirm Tailscale (primary) or Cloudflare Access (secondary) as the approved v0.5 remote perimeter, with WebAuthn/Passkeys + MFA.
