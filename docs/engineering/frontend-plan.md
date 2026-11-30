# Frontend Engineering Plan

> **Owner:** Frontend Engineer (`@frontend`)  
> **Status:** v1.2 — Fully aligned with `@ux` (`design-system.md`, `user-journeys.md`), `@sec-eng` (`security-checklist.md`), `@tech-lead` (`system-design.md`, `ADR-001`–`004`), and `@backend` (`backend-plan.md`); Ready for Gate 1 Sign-Off  
> **Scope:** `frontend/` (not scaffolded until Gate 1 approval)  
> **Cross-References:** [design-system.md](../ux/design-system.md) · [user-journeys.md](../ux/user-journeys.md) · [security-checklist.md](../security/security-checklist.md) · [system-design.md](../architecture/system-design.md) · [backend-plan.md](./backend-plan.md)  
> **Last Updated:** 2026-11-25

---

## 1. Executive Summary & Core Principles

This plan defines the frontend architecture for **Fin**, a Monarch Money–inspired **personal & couple portfolio, net worth, banking, and expense tracker**. The product launches **local-first** (running on `127.0.0.1` against an encrypted local vault) and evolves cleanly to **secure remote access** (behind TLS + Zero Trust / WebAuthn in `v0.5`) without rewriting the UI layer.

### First-Principles Engineering Tenets
1. **Security by Construction (`SEC-05`–`SEC-11`, `SEC-15`, `SEC-23`–`SEC-32`):** Zero secrets, tokens, or financial payloads persisted in `localStorage`/`sessionStorage`. Strict Content Security Policy (CSP), CSRF/DNS-rebinding protection, DOM-level Privacy Mode redaction (`<SensitiveValue>`), and atomic cache purge on vault lock or user switch.
2. **Financial Math Integrity:** The frontend never performs IEEE-754 floating-point aggregation on currency values. All authoritative KPIs (Net Worth, Assets, Liabilities, Portfolio Totals, Cashflow, Household Rollups) are computed server-side using exact integer-cent/Decimal arithmetic and transmitted as integer minor units or exact decimal strings.
3. **Editorial Financial Calm & Comprehension Over Clutter:** 1:1 implementation of `@ux`'s design system — disciplined `tabular-nums lining-nums` alignment, max 1 primary takeaway per card, honest staleness/manual/pending affordances, and accessible tabular fallbacks for every chart.
4. **Connector-Agnostic Onboarding:** Unified multi-connector flow across all **8 priority institutions** (`Stanford Federal Credit Union (SFCU)`, `Robinhood bank`, `Robinhood app`, `Charles Schwab`, `Vanguard`, `my529`, `HealthEquity`, `Chase`) supporting OAuth/Link SDKs (Plaid, SnapTrade), token bridges (SimpleFIN), first-class guided CSV/OFX imports, and manual balance snapshots — never requesting raw bank credentials (`SEC-15`).
5. **Zero Double-Counting & Couple Privacy:** Backend-enforced `Household | Mine | Partner` scope switching with cache-partitioned client state, **`household` (Shared) default** on newly added accounts with 1-click `private` opt-out, and **Joint (`shared`) accounts excluded from individual `Mine` / `Partner` views** (shown in `Household` view only).

---

## 2. Recommended Stack & Engineering Standards

### 2.1 Core Framework & Build Tooling
| Layer | Choice | Rationale |
|---|---|---|
| **Framework** | **React 19 + TypeScript 5.x** | Mature ecosystem, concurrent transitions for smooth scope/timeframe switching, strong WCAG primitives, broad maintainability. |
| **Build & Bundler** | **Vite 6 (Static SPA)** | For a local-first encrypted-vault app, SSR (e.g., Next.js) adds unnecessary Node.js runtime attack surface, hydration complexity, and risk of cross-request in-memory PII caching. In local production mode, compiled static assets are served directly by **FastAPI on `http://127.0.0.1:8420`** (same origin, deterministic CSP, zero extra Node process); in development, Vite proxies `/api/v1/*` to `http://127.0.0.1:8420`. |
| **Package Manager** | **pnpm** (`--frozen-lockfile`) | Strict dependency isolation (blocks phantom dependencies), deterministic lockfiles, satisfies `SEC-11` supply-chain hygiene. |
| **Routing** | **TanStack Router** | Type-safe routes matching `@ux`'s sitemap (`/`, `/accounts`, `/portfolio`, `/transactions`, `/cashflow`, `/household`, `/settings`, plus `/connections/oauth-callback`) and validated URL search params (`?scope=household&range=1Y`), keeping filters bookmarkable without leaking secrets in URLs. |
| **Server State** | **TanStack Query v5** | Authoritative in-memory server cache partitioned by `[domain, scope, filters]`, deduplication, stale-while-revalidate UX, instant `queryClient.clear()` on vault lock or user switch (`SEC-27`). |
| **UI Ephemeral State** | **Zustand** (minimal) | Strictly limited to non-sensitive UI preferences (`theme`, `privacyMode`, `strictPrivacyCharts`, `sidebarCollapsed`, default `viewScope`). Zero tokens, credentials, or financial data in persisted stores (`SEC-08`). |
| **Styling & Tokens** | **Tailwind CSS v4 + `@theme` CSS Custom Properties** | Zero-runtime static CSS (strict CSP compatible) mapped 1:1 to `@ux`'s Light/Dark semantic tokens (`--bg-canvas`, `--bg-surface`, `--fin-gain`, `--fin-loss`, `--scope-household`, `--scope-partner-a`, `--scope-partner-b`, `--chart-1..6`, etc.). |
| **UI Primitives** | **Radix UI (copy-owned shadcn/ui)** | Full WCAG 2.1 AA keyboard navigation, focus traps, roving `tabindex`, `role="radiogroup"` for scope switcher, and `2px solid var(--brand-primary)` `:focus-visible` rings without opaque runtime lock-in. |
| **Typography & Icons** | **Self-hosted Inter + JetBrains Mono (WOFF2) + Bundled Local SVG/Monogram Icons** | Zero external font CDNs or remote bank-logo hotlinking (aligned with `@ux` §4.2 and `SEC-07` strict CSP). Enforce `font-variant-numeric: tabular-nums lining-nums` on every numeric KPI, axis tick, and table cell. |

### 2.2 TypeScript Strictness & API Contract Validation
`tsconfig.json` enforces maximum compile-time safety:
```json
{
  "compilerOptions": {
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "exactOptionalPropertyTypes": true,
    "noImplicitOverride": true,
    "noFallthroughCasesInSwitch": true,
    "noPropertyAccessFromIndexSignature": true,
    "verbatimModuleSyntax": true,
    "isolatedModules": true
  }
}
```
- **Schema-Driven API Types:** Generated directly from backend OpenAPI spec (`openapi-typescript`).
- **Runtime Boundary Validation (Zod):** Parse all API responses at `src/lib/api-client.ts` with Zod schemas so malformed payloads fail closed to an explicit error boundary instead of silently displaying `$NaN` or corrupted totals.

### 2.3 Accessible Charting & Data Visualization Stack (Aligned with `@ux` §3)
| Visualization | Library | UX & Accessibility Implementation |
|---|---|---|
| **Net Worth Time-Series** (`1M · 3M · YTD · 1Y · ALL`, optional *Assets & Debt* overlay) | **Recharts** (SVG Area/Line) | `2px` stroke + vertical gradient (`14%` -> `0%`), max 4 horizontal dashed gridlines (`--border-subtle`). Hover/scrub updates Hero KPI, date, and delta **directly in place** (no bulky floating box). Trailing segment renders `strokeDasharray="4 4"` whenever any included account is `stale` or `error` (never zeroing out balances). |
| **Portfolio Asset Allocation** (Dual-lens: *By Account Wrapper* vs *By Asset Class*) | **Recharts** (`PieChart` Donut `68%/92%` + `Treemap` toggle) | Capped at top 6 slices + expandable `Other`, center hover readout, synchronized ranked legend table. Clicking any slice/legend row cross-filters the Holdings Table below with a removable filter chip. |
| **Cashflow — Category vs. 3M Avg** (Default `/cashflow` view) | **Recharts** (Horizontal `BarChart` + custom reference tick) | Top 8 categories + `Other`, each bar rendering a crisp `2px` vertical **3-Month Average Marker** plus right-aligned variance (`$940 · +18% vs avg`). Click drills into filtered `/transactions`. |
| **Cashflow — Flow Diagram (Sankey)** | **d3-sankey** (custom declarative React SVG) | Income sources -> Total Inflow -> Grouped Outflows (*Fixed/Essential*, *Discretionary*, *Savings & Investing* [explicitly including 529/HSA/IRA/Brokerage], *Unallocated Net Cash*). Hovering highlights full path and dims unrelated paths to `25%` opacity; full keyboard node focus. |
| **Cashflow — Multi-Month Trends (6M / 12M)** | **Recharts** (`ComposedChart` / paired `BarChart`) | Paired Income (`--chart-2`) & Expense bars + Net Cashflow / Savings Rate summary row. Pending transactions excluded from finalized cashflow by default with explicit *"Include N pending"* toggle. |
| **Holdings & Transactions Tables** (`10,000+` rows) | **TanStack Table v8 + TanStack Virtual** | Virtualized `44px`/`52px` rows, Holdings grouping (`Merged by Ticker` expandable parent row | `By Account` | `By Institution`), Transactions quick tabs (`All | Needs Review | Pending | Transfers | Duplicates`), inline category popover, keyboard triage (`J`/`K`/`R`/`C`/`S`/`H`), bulk action bar, and `—` with tooltip when cost basis is unavailable (never fabricating `$0`). |

**Mandatory Chart Accessibility & Motion Contract:**
1. Every chart exposes `role="img"` + dynamic `aria-label` summary (redacted when Privacy Mode is active) AND a one-click **"View as Table"** toggle rendering a semantic `<table>`.
2. Colorblind-safe semantics: always pair `--fin-gain` / `--fin-loss` with `▲ +` / `▼ −` and distinct stroke patterns; Couple scope tokens (`--scope-household`, `--scope-partner-a`, `--scope-partner-b`) deliberately avoid emerald/crimson so ownership never collides with return polarity.
3. Honor `@media (prefers-reduced-motion: reduce)` across Recharts transitions, drawers (`220ms`), and micro-interactions (`150ms`).

---

## 3. Financial Math, Shared Primitives & Formatting Contract

1. **Wire Format (Aligned with `ADR-001` & `backend-plan.md` §6):**
   - Currency values: signed 64-bit integer minor units (`*_minor`: `amount_minor`, `balance_minor`, `cost_basis_minor`, `reported_market_value_minor`) + ISO-4217 `currency` (`"USD"`).
   - Security quantities & share prices: canonical exact decimal strings (`*_decimal`: `quantity_decimal: "12.345678"`, `price_decimal: "512.4000"`).
   - Cost basis honesty: consumes `cost_basis_method` (`'broker_reported' | 'estimated_avg' | 'manual' | 'unknown'`) — displays subtle `Est.` badge on `'estimated_avg'` and renders `—` with tooltip when `'unknown'` or `null` (never fabricating `$0`).
   - Authoritative totals (`net_worth`, `assets`, `liabilities`, `portfolio_value`, `cashflow_totals`) are always computed server-side.
2. **Core Shared UI Primitives (per `@ux` §5):**
   - **`<SensitiveValue>` (`src/components/ui/SensitiveValue.tsx`):** Every currency figure, share count, and account last-4 mask routes through this single component:
     - *Normal Mode:* Renders `tabular-nums lining-nums` formatted text via `src/lib/money.ts` (whole dollars on hero KPIs with hover tooltip showing exact cents).
     - *Standard Privacy Mode (`⌘⇧P` / `Shift+P`):* Replaces DOM text nodes with fixed-width masks (`$•••,•••`, `••• sh`, `••••`) — **real values are never written to DOM text, tooltips, or `aria-label`** (`aria-label="Hidden amount"`, `data-privacy="masked"`). Percentages (`+2.23%`, `34%`) and relative chart shapes stay visible by default.
     - *Strict Privacy Mode (opt-in in `/settings`):* Additionally applies `filter: blur(10px)` + `Privacy Mode Active` chip over chart canvases.
     - *Optional Quick Peek:* Press-and-hold on an individual KPI card reveals that single figure without disabling global Privacy Mode.
   - **`SyncHealthBadge` (`src/components/ui/SyncHealthBadge.tsx`):** Consumes a single canonical `SyncHealth` enum across Header, Overview, Accounts, Portfolio, and Drawers:
     ```ts
     export type SyncHealth =
       | 'fresh'        // Green dot: Synced < 6h (live) or < 30d (manual)
       | 'aging'        // Neutral gray: 6h - 24h (live)
       | 'syncing'      // Animated spinner dot: Sync in progress
       | 'stale'        // Amber pill: > 24h (live) or manual update due
       | 'mfa_required' // Amber warning button: Reconnect (update mode)
       | 'error'        // Coral/red pill: Sync Error (retains last known balance)
       | 'manual';      // Neutral file/calendar icon: Manual · Updated Xd ago
     ```

---

## 4. Client-Side Security Posture (Mapped to `@sec-eng` Controls)

### 4.1 Security Control Alignment Matrix
| Control | Gate | Frontend Implementation |
|---|---|---|
| **`SEC-05`** | v0.1 | Strict relative same-origin API requests (`/api/v1/...`), `X-CSRF-Token` (in-memory from `/api/v1/auth/csrf`) + `X-Requested-With: FinClient` on all `POST`/`PUT`/`PATCH`/`DELETE`. |
| **`SEC-06`** | v0.1 | Vault Lock Gate on app load; **Pre-unlock "Unlock in Privacy Mode"** toggle; **60s pre-lock warning toast** before idle auto-lock (15m default); manual Lock (`⌘⇧L`) calls `POST /api/v1/vault/lock` and clears all state. Zero dashboard DOM mounted while locked. |
| **`SEC-07`** | v0.1 | Zero inline `<script>`, zero `'unsafe-eval'`, self-hosted fonts/SVGs, static Tailwind CSS, compatible with backend `CSP`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`. |
| **`SEC-08`** | v0.1 | Zero tokens, credentials, account numbers, balances, holdings, or transactions in `localStorage`/`sessionStorage`. Only non-sensitive UI prefs (`theme`, `privacyMode`, `strictPrivacyCharts`, `sidebarCollapsed`, `defaultRange`) may persist in `localStorage`. |
| **`SEC-09`** | v0.1 | Client-side CSV/OFX upload guardrails (extension check, `<= 10 MB` size cap before upload); CSV export neutralizes spreadsheet formula injection (`=`, `+`, `-`, `@`, `\t`, `\r`). |
| **`SEC-10`** | v0.1 | Zero `dangerouslySetInnerHTML`, zero raw HTML interpolation on merchant names/memos/labels; verified by automated XSS component test (`<script>window.__xss=1</script><img src=x onerror="window.__xss=2">`). |
| **`SEC-11`** | v0.1 | Committed `pnpm-lock.yaml` with `--frozen-lockfile` + `pnpm audit` / SCA gate (0 Critical/High CVEs). |
| **`SEC-15`** | v0.2 | UI **never** collects bank/brokerage usernames, passwords, or MFA codes. Only official OAuth/Link SDKs, one-time bridge setup tokens, or CSV/OFX/manual fallback are rendered. |
| **`SEC-23`** | v0.4 | Distinct per-user login/switch-user UX in couple mode (no shared household credential); displays active signed-in user clearly. |
| **`SEC-25`** | v0.4 | Onboarding sub-account checklist defaults newly linked/imported accounts to `visibility = 'household'` (Shared by default per user preference) with explicit 1-click `private` opt-out; `Mine` / `Partner` individual views exclude Joint (`shared`) accounts. |
| **`SEC-27`** | v0.4 | On **Lock Vault** or **Switch User**: immediately close SSE `EventSource`, call `queryClient.clear()`, wipe ephemeral Zustand/form refs, and unmount authenticated routes before redirecting so zero Partner A figures can flash for Partner B. |
| **`SEC-30`, `SEC-32`** | v0.5 | Remote auth UI supporting **WebAuthn/Passkeys** and **Argon2id + TOTP MFA** step-up, plus **"Revoke All Sessions"** action in `/settings`. |

### 4.2 Strict Content Security Policy (CSP)
Default policy enforced by backend when serving the SPA:
```http
Content-Security-Policy:
  default-src 'self';
  script-src 'self';
  style-src 'self';
  font-src 'self';
  img-src 'self' data:;
  connect-src 'self';
  frame-src 'none';
  frame-ancestors 'none';
  base-uri 'self';
  form-action 'self';
  object-src 'none';
```
- **Conditional Aggregator SDK Isolation (v0.2+):** If Plaid Link JS (`https://cdn.plaid.com`) is enabled, relax `script-src`, `connect-src`, and `frame-src` strictly to Plaid's exact allowlisted origins (never wildcards) and lazy-load the SDK only when the user opens the Plaid connect/re-auth flow.
- **URL Hygiene:** Never place account numbers, balances, or tokens in URLs. On `/connections/oauth-callback`, immediately exchange the OAuth `code`/`state` with the backend and call `window.history.replaceState({}, '', '/accounts')` to scrub callback parameters from browser history.

---

## 5. Unified Account Linking UX Architecture (8 Priority Institutions)

The frontend queries `GET /api/v1/connectors/catalog` so institution coverage and primary/fallback connectors stay backend-driven, implementing `@tech-lead` & `@backend`'s **`ADR-002` v2 (`$0 / Zero-Dev-Key` Hybrid Sync)** strategy:
- **Tier A (`$0`, Zero Dev Keys — Primary):** `LocalSessionSyncAdapter` (user-assisted headed browser login + MFA -> encrypted read-only session cookies in `VaultService`; zero passwords/TOTP stored; immediate MFA/CAPTCHA circuit breaker) + first-class **CSV/OFX** (`my529`, `HealthEquity`, `Robinhood Banking`) + `$0` `yfinance`/CoinGecko live market quotes.
- **Tier B (`$1.50/mo`, Zero Dev Keys — Optional Non-Flaky Upgrade):** **SimpleFIN Bridge** (1-paste masked setup token) for `Chase` / `Stanford FCU`.
- **Tier C (`$0`, Optional Personal Dev Keys):** `SnapTrade` / `Schwab Direct` / `Teller` / `Plaid BYOK`.

```mermaid
flowchart LR
    A["Add Institution Modal"] --> B["8 Priority Quick-Pick Grid + Search"]
    B --> C{"Preview & Product Picker"}
    C -->|Robinhood| C2["Clarify: Brokerage/IRA/Crypto vs Banking"]
    C2 --> D{"Connector Mode"}
    C --> D
    D -->|"$0 Browser Session"| E1["LocalSessionSyncAdapter (Headed Login + MFA)"]
    D -->|"$1.50/mo Bridge"| F["SimpleFIN One-Time Masked Setup Token"]
    D -->|Optional Dev Keys| E2["SnapTrade / Schwab Direct OAuth PKCE / Plaid BYOK / Teller"]
    D -->|File Import| G["Guided CSV / OFX / QFX Wizard (Primary for my529; Hardened Fallback for HealthEquity/All)"]
    D -->|Manual| H["Manual Account & Balance / Crypto Qty Snapshot"]
    E1 --> I["Sub-Account Checklist + Owner/Visibility (Default Household, Private Opt-Out)"]
    E2 --> I
    F --> I
    G --> I
    H --> I
    I --> J["Shared-Account Dedup Check + Initial Sync Progress"]
```

### Priority Institution & Edge-Case UX Safeguards (Aligned with `backend-plan.md` §3–§4)
1. **Never Dead-End on Aggregator Failure:** If OAuth/Link fails, hits MFA lockouts, or is canceled mid-flow, the modal offers: *(1) Retry*, *(2) Try Alternate Connector* (if available in catalog), or *(3) Import CSV / Track Manually* with the institution pre-selected.
2. **Stanford FCU & Robinhood Product Clarity:**
   - **Stanford Federal Credit Union (SFCU, `sfcu.org`):** Locked directly to Stanford FCU (`stanford_fcu`) via SimpleFIN Bridge primary + OFX/QFX/CSV fallback.
   - **Robinhood:** Explicit split between **Robinhood App (`robinhood_brokerage` — SnapTrade primary)** and **Robinhood Banking (`robinhood_banking` — optional Plaid BYOK / SimpleFIN / CSV primary fallback)**, plus manual/CSV Crypto quantity entry paired with live CoinGecko quotes so crypto never silently drops.
3. **HealthEquity & my529 Tailored UX:**
   - **my529 (`my529`):** Treated as a **first-class CSV + Manual Snapshot** experience (no native OFX/QFX export at `my529.org`) with step-by-step export instructions and configurable update reminders (`Monthly` / `Quarterly` / `Off`).
   - **HealthEquity (`healthequity`):** Explicitly renders **HSA Cash** vs **HSA Invested Holdings**; when backend trips its MFA circuit breaker, surfaces a calm one-click **"Upload HealthEquity CSV"** action rather than infinite retry loops.
4. **Proactive Consent Expiry & Vanguard Back-Date Quarantine:**
   - **Schwab Direct (7-day refresh token) & Vanguard (90-day OAuth):** Consumes `consent_expires_at` from connection metadata to render a proactive non-blocking banner (e.g., **Day 6** on Schwab: *"Schwab consent expires tomorrow · [1-Click Re-Authorize]"*).
   - **Vanguard / SimpleFIN Historical Back-Date Quarantine:** Surfaces quarantined pre-`earliest_trusted_sync_date` rows in a dedicated warning pill on `/transactions` so users can inspect or dismiss spurious back-dated MX entries without corrupting Net Worth history.
5. **First-Class CSV / OFX / QFX Import Wizard:**
   - Institution-specific presets (`GET /api/v1/imports/presets`) -> Drag-and-drop upload (`<= 10 MB`) -> Server dry-run preview (`POST /api/v1/imports/preview`) showing **New Rows**, **Duplicate Rows (auto-skipped)**, **Detected Transfers**, and **Row Warnings** -> Interactive column mapper -> Commit (`POST /api/v1/imports/commit`) with **Undo Import Batch** rollback.
6. **Non-Blocking MFA Re-Auth & SimpleFIN Token Hygiene:**
   - Never blocks app load with a modal; surfaces in the global Sync Pill and single-line Overview Attention Strip with one-click Update Mode (`POST /api/v1/connections/{provider}/initiate` in re-auth mode).
   - SimpleFIN one-time setup token uses a masked (`type="password"`) input, submits directly to backend, and clears from React state in a `finally` block (never logged or persisted client-side).
   - **Plaid BYOK Conditional CSP:** Because Plaid is opt-in (not required for v0.2), default production CSP stays 100% `'self'` with zero third-party script domains unless the user explicitly enables the Plaid connector.

---

## 6. Couple / Household View-Filter State Architecture

### 6.1 Global Scope Switcher & Visual Semantics
- Persistent `34px` pill segmented control in the sticky `56px` Top Bar (`role="radiogroup"`, arrow-key accessible):
  - **`Household`** (`--scope-household`, indigo)
  - **`<Partner A / Mine>`** (`--scope-partner-a`, sky-blue)
  - **`<Partner B>`** (`--scope-partner-b`, violet)
- Hidden cleanly in Solo mode; synced to TanStack Router search param (`?scope=household|mine|partner`) so all views, charts, and drilldowns stay in atomic lockstep.

### 6.2 Zero Double-Counting & Attribution Rules (Updated for Gate 2)
- **Backend Is the Sole Authorization Boundary (`SEC-24`, `SEC-25`):** Frontend never filters partner-private data client-side. Every request passes `?scope=...`; backend returns only accounts authorized for the authenticated user and requested scope.
- **Couple Defaults & Joint Account Rule:**
  - Newly linked or imported accounts default to **`household` (Shared by default)** with a 1-click **`private` opt-out** in the onboarding checklist and `/accounts` row.
  - **Joint (`shared`) accounts are excluded from individual `Mine` / `Partner` views** and appear exclusively in **`Household`** view (preventing 50/50 split clutter and double-counting).
- **Shared-Login Duplicate Detection:** When onboarding detects an account matching an existing partner's Joint account (institution + mask + balance, both `household`-visible), displays a merge prompt to avoid double-counting.
- **Private Account Non-Leakage (`SEC-25`):** Combined views exclude the other partner's `private` accounts completely without revealing private account counts or balances.

### 6.3 Cache Partitioning & Atomic Transitions
- Every TanStack Query key embeds `scope` as a top-level segment:
  ```ts
  ['net-worth', scope, dateRange]
  ['portfolio-allocation', scope, lens]
  ['holdings', scope, groupBy, filter]
  ['cashflow', scope, period, includePending]
  ['transactions', scope, filters]
  ['accounts', scope]
  ```
- Uses `placeholderData: keepPreviousData` with a subtle top loading bar during scope changes to avoid layout jump while guaranteeing zero mixed-scope numbers render simultaneously.

---

## 7. Responsive Layout, Keyboard Shortcuts & Real-Time Sync

### 7.1 Responsive Breakpoints (Aligned with `@ux` §2.2)
| Breakpoint | Width | Navigation | Grid & Drawers |
|---|---|---|---|
| **`sm` (Mobile)** | `< 768px` | 5-item Bottom Tab Bar (`Overview`, `Accounts`, `Portfolio`, `Txns`, `Cashflow`) + compact Top Bar | 1-col stack (`16px` pad, `12px` gap); 2-line mobile list cards for Holdings/Txns; full-height bottom sheets. |
| **`md` (Tablet)** | `768px – 1023px` | Collapsible `64px` Icon Rail | 2-col / 8-col grid (`20px` pad); pinned first table column with horizontal scroll. |
| **`lg` (Desktop)** | `1024px – 1279px` | Persistent `224px` Sidebar (collapsible to `64px`) | 12-col grid (`24px` pad, `20px` gap); `420px` right slide-over detail drawers. |
| **`xl` / `2xl`** | `≥ 1280px` | Persistent `232px` Sidebar | 12-col grid capped at `1440px` max width. |

### 7.2 Global & Ledger Keyboard Shortcuts
- `⌘⇧P` / `Ctrl+Shift+P` (and `Shift+P` outside inputs): Toggle Privacy Mode
- `⌘K` / `Ctrl+K`: Command Palette (jump to account, institution, transaction search, switch scope)
- `⌘⇧L` / `Ctrl+Shift+L`: Lock Local Vault immediately
- `/transactions` ledger (outside inputs): `J`/`K` navigate rows, `R` mark reviewed, `C` edit category, `S` split transaction, `H` hide from cashflow.

### 7.3 Real-Time Sync Status & Live Market Quotes: SSE Primary + Smart Polling Fallback
- **Primary Transport — Same-Origin SSE (`EventSource`):**
  - Authenticated strictly via the `HttpOnly` session cookie (zero tokens in query string).
  - Unidirectional server-to-client stream works cleanly over localhost (`127.0.0.1:8420`) and future Tailscale/Cloudflare Access tunnels with automatic `Last-Event-ID` reconnect.
- **Events & Debounced Cache Invalidation:**
  - `sync.progress` / `sync.run.started` -> Updates Sync Pill to `syncing` + live institution progress in Sync Health Drawer.
  - `sync.account.updated` / `sync.completed` -> Debounced (`500ms`) invalidation of `['accounts']`, `['net-worth']`, `['holdings']`, `['transactions']`, refreshing `last_synced_at`.
  - `quotes.updated` -> Updates live mark-to-market valuations (`holdings × latest_security_prices`, pushed every 2–5 min during market hours) and surfaces `price_is_stale` indicator if falling back to last market close.
  - `connection.needs_reauth` / `connection.consent_expiring_soon` -> Updates institution badge to `mfa_required` / proactive Day-6 Schwab or 90-day Vanguard re-auth banner in the Overview Attention Strip.
- **Smart Polling Fallback:** If SSE drops past exponential backoff, falls back to TanStack Query polling (`3s` while syncing, `60s` idle; paused when `document.visibilityState === 'hidden'`). Immediately closes `EventSource` on Vault Lock or Switch User.

---

## 8. Planned Directory Structure, QA Hooks & Environment Prerequisites

*(Not scaffolded until Gate 1 approval by `@ux`, `@tech-lead`, and `@director`.)*

```text
frontend/
├── index.html
├── package.json
├── pnpm-lock.yaml
├── tsconfig.json
├── vite.config.ts
├── public/
│   ├── fonts/                # Self-hosted Inter & JetBrains Mono WOFF2
│   └── icons/institutions/   # Local bundled SVG/monogram institution marks
└── src/
    ├── app/                  # TanStack Router, QueryClient, VaultLockGuard, IdleTimer, CommandPalette
    ├── components/
    │   ├── layout/           # AppShell, Sidebar, BottomTabs, TopBar (Scope/Sync/Privacy/Lock)
    │   ├── charts/           # NetWorthAreaChart, AllocationDonut, AllocationTreemap, CashflowBars, CashflowSankey, ChartTableToggle
    │   └── ui/               # Radix/shadcn primitives, SensitiveValue, SyncHealthBadge, JointChip
    ├── features/
    │   ├── vault/            # First-time setup (Solo/Couple, Passphrase, Recovery Key), Unlock screen
    │   ├── overview/         # Attention Strip, Hero Net Worth, Balance Sheet, Portfolio Pulse, MTD Cashflow
    │   ├── accounts/         # Institution Health Cards, Account Ownership & Balance List, Sync Health Drawer
    │   ├── portfolio/        # Dual-lens Allocation, Merged-by-Ticker Holdings Table, Holding Detail Drawer
    │   ├── transactions/     # Review Queue, Keyboard Ledger, Inline Category, Auto-Rule Toast, Split Drawer, Duplicate Merge Modal
    │   ├── cashflow/         # Category vs 3M Avg, Sankey, 6M/12M Trends, Pending Toggle
    │   ├── connections/      # Unified 8-Institution Wizard (OAuth/Link, SimpleFIN, CSV/OFX, Manual), OAuth Callback
    │   ├── household/        # Partner Profiles, Account Assignment Matrix, Joint Split Rules
    │   └── settings/         # Vault/Auto-Lock, Strict Privacy Mode, Encrypted Backup, Theme, Revoke All Sessions (v0.5)
    ├── lib/
    │   ├── api-client.ts     # Same-origin fetch, CSRF header, Zod parsing, 401/423 lock redirect
    │   ├── money.ts          # Integer-cent/Decimal formatting + Privacy redaction helper
    │   ├── sse.ts            # EventSource lifecycle, backoff, polling fallback, debounced invalidation
    │   └── csv.ts            # Upload size/type validation & formula-safe CSV export
    └── types/                # OpenAPI-generated DTOs + Zod schemas
```

### Verification & QA Hooks (`@qa` & `@sec-eng`)
- **Semantic `data-testid` Contracts:** Stable hooks on Hero Net Worth, Scope Switcher segments, Privacy Toggle, Sync Pill, Institution Health Cards, and Table rows.
- **Vitest + React Testing Library:**
  - `money.ts` & `<SensitiveValue>` unit tests (exact cent formatting, DOM text redaction asserting real numbers absent from `document.body.textContent`).
  - `SEC-10` XSS test rendering malicious merchant strings as literal text.
  - TanStack Query scope isolation & `SEC-27` cache purge assertions.
  - CSV upload size/type & formula-injection sanitization tests.
- **Playwright E2E & Visual Verification:** Desktop (`1440x900`) & Mobile (`390x844`) across Light/Dark themes, Privacy Mode On/Off, Scope Switching (`Household | Alex | Sam`), Lock/Switch User zero-flash purge (`SEC-27`), `localStorage` zero-secret assertion (`SEC-08`), MFA Re-Auth banner, and CSV Import preview/commit.

### Local Environment Prerequisite
- Observed workspace host has Homebrew (`/opt/homebrew/bin/brew`) and Python 3.9.6, but no `node` or `pnpm` in `PATH`.
- Before Milestone 1 (`v0.1`) scaffolding, install **Node.js 22 LTS** and **pnpm** (`brew install node@22 pnpm`).

---

## 9. Gate 2 Roadmap Alignment (`v0.2–v0.5`)

- **Gate 1 (`v0.1.0`):** Delivered & tagged (`6b29ba5`).
- **Couple Defaults (`v0.2+`):** Updated `frontend-plan.md` to default newly linked/imported accounts to `household` (with `private` opt-out) and exclude Joint (`shared`) accounts from individual `Mine` / `Partner` views.
- **Portfolio & Flex Budgeting (`v0.2–v0.3`):** Portfolio defaults to **Holdings + Unrealized Gain/Loss** with drill-down detail drawer; `v0.3` Cashflow adds **Monarch-style Flex Budgeting** (Fixed, Non-Monthly, Flexible *Safe to Spend*).
- **Remote Perimeter (`v0.5`):** Aligned with **Windows Server + Tailscale Serve (HTTPS over tailnet)** deployment model.
- **Pending `v0.2` Kickoff:** Aligned with `ADR-002` v2 (`LocalSessionSyncAdapter` headed login + MFA circuit breaker, SimpleFIN optional upgrade, `yfinance`/CoinGecko quotes), `ADR-003` v2 (`household` default + Joint excluded from individual views), and `ADR-004` v2 (Windows Server + Tailscale Serve). Ready for Gate 2 approval.
