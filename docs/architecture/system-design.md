# System Design — Fin (Personal & Couple Finance Tracker)

**Owner:** Tech Lead (`tech-lead`)
**Status:** Gate 2 Review (`v0.2–v0.5` — Updated per User `#70`: `$0`/no-dev-key `LocalSessionSync`, `household`-default + Joint-excluded Couple rules, Windows Server + Tailscale Serve)
**Last Updated:** 2026-11-25

---

## 1. System Overview & Architectural Goals

**Fin** is a local-first, security-hardened personal and couple financial platform inspired by Monarch Money. It provides unified tracking of investment portfolios, real-time net worth, bank and credit card accounts, expenses/cashflow, and shared vs. private couple finances across 8 priority institutions (**Stanford Federal Credit Union (SFCU)**, **Robinhood Banking**, **Robinhood App**, **Charles Schwab**, **Vanguard**, **my529**, **HealthEquity**, **Chase**).

### Core Architectural Principles
1. **First-Principles Simplicity**: Single local encrypted database, clean modular monolith backend, static SPA frontend, zero unnecessary cloud infrastructure.
2. **Defense-in-Depth Security**: Full-database AES-256 encryption (SQLCipher), envelope-encrypted aggregator credentials, strict loopback binding in local mode, mandatory server-side partner privacy enforcement, and read-only aggregator scopes.
3. **Exact Financial Arithmetic**: Zero IEEE-754 floating-point math anywhere in financial calculations. Currency is stored as signed 64-bit integer minor units (cents); share quantities and prices use arbitrary-precision `Decimal`.
4. **Aggregator-Agnostic Extensibility**: Every institution data source sits behind a uniform `InstitutionConnector` contract with capability negotiation, supporting multiple aggregators plus first-class CSV/OFX/manual fallback.
5. **Clean Local-to-Remote Evolution**: Identical application codebase transitions from loopback-only local use (`v0.1–v0.4`) to Zero-Trust remote access (`v0.5`) via explicit configuration gates and mandatory remote security hardening.

---

## 2. High-Level Architecture

```mermaid
flowchart TB
    subgraph Client["Browser Client (React + TypeScript SPA)"]
        UI["Dashboard / Portfolio / Cashflow / Household Views"]
        Privacy["Privacy Blur Toggle & Zero-Token Storage"]
        SSEClient["SSE Sync Status Listener"]
    end

    subgraph Backend["Local Backend Service (127.0.0.1:8420 — FastAPI / Python 3.12+)"]
        API["REST API + OpenAPI 3.1 (/api/v1/*) + SSE (/api/v1/events/*)"]
        Auth["Session Auth, CSRF, Host Guard & ViewerContext Policy"]
        Domain["Domain Services (Net Worth, Portfolio, Cashflow, Household, Rules)"]
        Sync["Sync & Reconciliation Engine (Idempotent Upsert, Dedup, Transfer Netting)"]
        Scheduler["In-Process Async Scheduler (APScheduler)"]
        Registry["Connector Registry & Institution Profiles (8 Priority Institutions)"]
        VaultSvc["Credential Vault Service (HKDF + AES-256-GCM / OS Keychain)"]
    end

    subgraph Connectors["Pluggable InstitutionConnector Adapters (Read-Only)"]
        AggA["Aggregator Adapters (SimpleFIN / SnapTrade / Plaid / Direct APIs)"]
        Import["File Import Adapters (CSV / OFX / QFX Institution Parsers)"]
        Quotes["Market Quote Adapter (Public Ticker/ETF/Crypto Quotes)"]
        Manual["Manual Entry & Valuation Adapter"]
    end

    subgraph Storage["Local Encrypted Persistence"]
        DB[("SQLCipher DB (AES-256 + HMAC-SHA512)\nWAL Mode, Single File")]
        Keychain["macOS Keychain / Argon2id Vault Passphrase"]
        Backup["Encrypted Local Backups (.enc)"]
    end

    UI <-->|"HTTPS / Localhost HTTP\nHttpOnly SameSite=Strict Cookie"| API
    SSEClient <-->|"SSE Stream"| API
    API --> Auth --> Domain
    Domain --> Sync
    Scheduler --> Sync
    Sync --> Registry
    Sync --> VaultSvc
    Registry --> AggA
    Registry --> Import
    Registry --> Quotes
    Registry --> Manual
    Domain --> DB
    Sync --> DB
    VaultSvc --> DB
    VaultSvc <--> Keychain
    DB -.->|"Encrypted Export"| Backup
```

---

## 3. Architectural Components & Boundaries

### 3.1 Presentation Layer (`frontend/`)
- **SPA Architecture**: React 19 + strict TypeScript + Vite 6 + pnpm + TanStack Router / Query v5 / Table v8 + Tailwind CSS v4 + Radix/shadcn + Recharts + `d3-sankey`. In local production mode, compiled static assets are served directly from FastAPI on the same origin (`http://127.0.0.1:8420`), simplifying CSP and enabling `HttpOnly; SameSite=Strict` session cookies without cross-origin token handling.
- **Security Posture (`SEC-07`, `SEC-08`, `SEC-10`, `SEC-27`)**:
  - Zero tokens, passwords, or raw financial caches stored in `localStorage` or `sessionStorage`.
  - Strict Content-Security-Policy (`default-src 'self'`, disallow inline scripts/eval, self-hosted fonts & local institution SVG icons, `frame-ancestors 'none'`, `Cache-Control: no-store` on `/api/*`).
  - Global **DOM-Level Privacy Mode** (`<SensitiveValue>`, shortcut `Shift+P` / `⌘⇧P`) redacts figures directly in React render so real balances never appear in DOM text nodes or `aria-label`s.
  - Instant `queryClient.clear()` + `EventSource.close()` on Vault Lock (default 15 min idle auto-lock) or Switch User (`SEC-06`, `SEC-27`).
- **Household View State**: `Household | Mine | Partner` selector passes `?scope=household|mine|partner` to backend APIs; backend computes exact deduplicated aggregations (frontend never receives Partner's private accounts).

### 3.2 API & Security Boundary (`backend/app/api/`, `backend/app/security/`)
- **Loopback Enforcement (`SEC-04`)**: Binds strictly to `127.0.0.1` in `local` mode.
- **Request Guards (`SEC-04`, `SEC-05`, `SEC-06`, `SEC-08`)**:
  1. `TrustedHostMiddleware` rejecting non-loopback `Host` headers in local mode with `403 Forbidden` (blocks DNS rebinding).
  2. Strict `Origin`/`Referer` + CSRF token (`X-CSRF-Token` / `Sec-Fetch-Site: same-origin`) validation on all `POST`/`PUT`/`PATCH`/`DELETE` routes.
  3. Centralized log & error redaction stripping tokens, secrets, passwords, cookies, and account numbers before output.
  4. Mandatory `ViewerContext(user_id, household_id, role)` injected via auth dependency into every domain and repository call.
- **API Contract**: Versioned REST JSON under `/api/v1/` with auto-generated OpenAPI 3.1 spec used to generate strict TypeScript client types + Zod runtime schemas.
  - `/api/v1/auth/*` & `/api/v1/vault/*` — Vault unlock/lock, CSRF token (`/api/v1/auth/csrf`), session login/logout, revoke-all-sessions, passkey/MFA (remote)
  - `/api/v1/household/*` — Household profile, member management, shared account linking/dedup
  - `/api/v1/connectors/catalog` — Supported institution catalog & provider capabilities
  - `/api/v1/connections/*` — Link institution (aggregator OAuth PKCE/token or SimpleFIN claim), update-mode reauth, sync trigger, revoke & purge, health status
  - `/api/v1/imports/*` — Guided CSV/OFX/QFX dry-run preview, commit, and batch rollback (XXE-safe, <= 10 MB, formula-safe export per `SEC-09`)
  - `/api/v1/accounts/*` — Accounts CRUD, ownership/visibility settings, balance history
  - `/api/v1/portfolio/*` — Holdings, asset allocation (wrapper & asset class), cost basis, live valuation, performance
  - `/api/v1/transactions/*` — Search, filter, categorize, split, internal transfer linking
  - `/api/v1/net-worth/*` — Real-time net worth breakdown & historical time-series
- **Canonical API Query & Stream Conventions** *(standardized across `@backend` and `@frontend`)*:
  - Household lens query parameter: `?scope=household|mine|partner` across all aggregate, account, portfolio, cashflow, and transaction endpoints.
  - Real-time SSE endpoint: `GET /api/v1/events/sync-stream` (same-origin cookie-authenticated, **per-user filtered via `ViewerContext`** so Partner A's private account sync/reauth events are never emitted to Partner B, auto-closed on Vault Lock).
  - Monetary DTO fields: `*_minor` (integer cents) + `currency` (`"USD"`) + `*_decimal` strings for quantities/prices; zero floats.

### 3.3 Domain Services & Financial Math Engine (`backend/app/domain/`)
- **Net Worth Engine**:
  - Computes `Net Worth = SUM(assets) - SUM(liabilities)` strictly in integer minor units (`int` cents).
  - Deduplicates joint/shared accounts by distinct `account_id` and honors `merged_into_account_id` so two partners linking the same joint login never double-count.
- **Portfolio & Valuation Engine**:
  - Aggregates holdings by security across brokerage, IRA, 401(k), HSA (`HealthEquity`), and 529 (`my529`).
  - Combines brokerage-synced share quantities (`Decimal`) with latest prices (from brokerage sync or optional market quote refresh) to produce real-time valuations while clearly labeling staleness for non-exchange-traded funds (e.g., my529 age-based options, mutual funds priced at market close).
- **Cashflow & Categorization Engine**:
  - Applies deterministic categorization rules (`merchant`, `raw_description`, `account_id`, `amount_range`). Any `regex` rule operator MUST be ReDoS-safe (linear-time regex engine such as `google-re2` / bounded pattern length <= 256 chars + strict match timeout).
  - Automatically detects and links **internal transfers** (e.g., Stanford FCU checking -> Chase credit card payment, Checking -> Robinhood/Vanguard contribution) so transfers are excluded from spending and income KPIs, while redacting counterparty metadata if one side is a partner's `private` account.
- **Household Authorization Guard**:
  - Enforces `visibility = 'household' OR owner_user_id = viewer.user_id` at the SQL repository layer for accounts/holdings/transactions, and strict owner-only `owner_user_id = viewer.user_id` for `institution_connections` and `sync_runs` (`SEC-26`). No service or SSE stream can leak a partner's private accounts, holdings, transactions, connection logs, or net worth delta.

### 3.4 Sync & Reconciliation Engine (`backend/app/sync/`)
- **Idempotent Pipeline**:
  1. Acquire per-connection lock (prevents concurrent sync races).
  2. Decrypt connector credentials in-memory via `VaultService`; never log credentials.
  3. Call `InstitutionConnector` methods according to declared capabilities.
  4. Normalize currency/quantities into exact `int` minor units and `Decimal`.
  5. Upsert accounts, reconcile pending-to-posted transactions via `(account_id, external_tx_id)` or `dedup_hash`, update holdings snapshots, and record daily `balance_snapshots`.
  6. Run transfer-pair detection and categorization rules on new transactions.
  7. Record `sync_runs` telemetry (counts, status, redacted error code) and publish SSE event.
- **Failure Isolation**: A failing or MFA-expired institution (e.g., Vanguard or HealthEquity requiring re-auth) marks only that connection `mfa_required` / `error` while preserving last-known-good balances/holdings and surfacing an actionable stale badge in the UI.

### 3.5 Encrypted Persistence & Vault (`backend/app/db/`)
- **SQLCipher (AES-256-CBC + HMAC-SHA512)** stores all application data in a single encrypted file (`~/.local/share/fin/vault.sqlcipher` or user-configured path outside the git repo).
- **Envelope Encryption for Credentials**: Aggregator tokens/bridge URLs are additionally encrypted with `AES-256-GCM` using a dedicated subkey derived via `HKDF-SHA256` from the master vault key (or stored in macOS Keychain), ensuring defense in depth.
- **Schema Migrations**: Managed via Alembic with automated pre-migration encrypted backup snapshots.

---

## 4. Architecture Decision Records (ADRs)

| ADR | Title | Status | Summary |
| --- | --- | --- | --- |
| [ADR-001](adr-001-tech-stack-and-storage.md) | Tech Stack, Encrypted Storage & Exact Financial Arithmetic | Proposed | Python 3.12 + FastAPI + SQLCipher + React/TS SPA; integer-cent currency & `Decimal` shares |
| [ADR-002](adr-002-connector-and-aggregator-architecture.md) | Extensible Connector & Hybrid Aggregator Architecture | Proposed | Uniform `InstitutionConnector` interface, hybrid aggregators + CSV/OFX/manual fallback for all 8 institutions |
| [ADR-003](adr-003-household-data-model.md) | Multi-User & Couple Household Data Model | Proposed | Individual/shared ownership, private/household visibility, joint account dedup, repository-level isolation |
| [ADR-004](adr-004-local-to-remote-deployment.md) | Local-First to Secure Remote Access Evolution | Proposed | Loopback-only local mode (`v0.1–v0.4`) -> Zero-Trust Tailscale/Cloudflare Access + mandatory MFA/TLS gate (`v0.5`) |

---

## 5. Agentic Workflow Decomposition Plan (`.agent/skills/`)

To keep recurring engineering, security, and release tasks composable and reliable, workflows are packaged as standard `SKILL.md` modules under `.agent/skills/`:

1. **`add-institution-connector`** (`.agent/skills/add-institution-connector/SKILL.md`): End-to-end checklist for adding/updating an aggregator adapter or CSV/OFX parser with synthetic golden fixtures, exact-math verification, and doc sync.
2. **`security-audit`** (`.agent/skills/security-audit/SKILL.md`): Repeatable audit verifying secret hygiene, SQLCipher encryption, localhost/CSRF hardening, partner account isolation, and dependency audits against `docs/security/security-checklist.md`.
3. **`cut-release`** (`.agent/skills/cut-release/SKILL.md`): Enforces QA sign-off -> Security sign-off -> Director approval -> git tag -> smoke test -> PgM tracker archival.
4. **`update-architecture-docs`** (`.agent/skills/update-architecture-docs/SKILL.md`): Keeps `docs/architecture/` and ADRs synchronized with code and schema changes.

Future skills to add in `v0.2+`:
- `add-categorization-rules`: Test and validate batch transaction categorization / transfer-netting rules against synthetic fixtures.
- `run-reconciliation-check`: Verify net worth identities, holding valuations, and transfer netting across a local vault backup.

---

## 6. Local Development Prerequisites

Verified on target macOS environment (Apple Silicon / Homebrew available):
- `git` (installed)
- `brew install python@3.12 sqlcipher uv node pnpm` (to be installed during `v0.1` environment bootstrap after Gate 1 approval)
- Optional security tooling: `brew install gitleaks` for pre-commit / CI secret scanning.

---

## 7. Cross-Functional Alignment Tracker (Pre-Gate 1)

- [x] Reconcile ADR-002 provider matrix with `@backend`'s 8-institution aggregator research (`docs/engineering/backend-plan.md`): SimpleFIN + SnapTrade + optional Schwab Direct/Teller/Plaid BYOK + first-class CSV/OFX for my529/HealthEquity/Robinhood Banking + decoupled Market Data Service.
- [x] Reconcile security controls across ADR-001, ADR-003, ADR-004 with `@sec-eng`'s threat model & P0 checklist (`SEC-01`–`SEC-35` in `docs/security/security-checklist.md`).
- [x] Confirm API, SSE (`/api/v1/events/sync-stream`), `?scope=` lens param, CSP, and DOM Privacy Mode contracts align with `@frontend`'s plan (`docs/engineering/frontend-plan.md`) and `@ux`'s design system (`docs/ux/design-system.md`).
- [x] Confirm financial invariants, SFCU = Stanford FCU lock, and test fixtures align with `@qa`'s strategy (`docs/qa/test-strategy.md`).
