# Product Vision & Roadmap

> **Status:** v1.8 (`v0.1.0`–`v3.5.0` shipped; **`v3.6.0`** in kickoff — see [v3.6-tickets.md](./v3.6-tickets.md))  
> **Owner:** Product Management (`pm`)  
> **Inspired By:** Monarch Money (clarity, household collaboration, unified net worth + portfolio + cashflow) & Alphanso.ai (executive wealth, tax & advisor widgets)

---

## 1. Product Vision

Build a **private, local-first personal and household wealth operating system** that gives individuals and couples a single, trustworthy, real-time view of their entire financial life—investment portfolios, net worth, bank accounts, credit cards, and cashflow—without surrendering sensitive financial data to a third-party SaaS cloud or sacrificing visibility into niche tax-advantaged institutions.

### Core Product Principles
1. **Clarity Over Clutter:** Inspired by Monarch Money, surface answers to the questions people actually ask (*"What is our net worth today?", "Where did our money go this month?", "How is our portfolio allocated across taxable vs. tax-advantaged accounts?"*) with clean visual hierarchy and zero ad-tech/upsell noise.
2. **Security & Data Sovereignty First:** Financial credentials, balances, and transaction history belong to the user. The system starts **local-first** (encrypted local vault, `localhost`-only binding, read-only institution access) with a deliberate, hardened path to **Zero-Trust remote access** later.
3. **Resilient Aggregation with Graceful Degradation:** Lean into proven aggregators to automate syncing across the 8 priority institutions, while treating **CSV/OFX/QFX import and manual snapshots as first-class citizens** so MFA hiccups or aggregator blind spots never break the user's net worth picture.
4. **Couple-Ready from Day One:** Model account ownership (`ownership_scope`: `individual` | `shared`) and visibility (`household` [default] | `private` opt-out) plus joint-login merge fields (`merged_into_account_id`) in the v0.1 data schema so transitioning to Couple/Household Mode requires zero data migration. **Joint (`shared`) accounts appear in `Household` view only** (excluded from `Mine`/`Partner` individual views to eliminate 50/50 split clutter and double-counting).
5. **Radical Data Freshness & Trust Transparency:** Every number clearly communicates its provenance (`Synced`, `Imported`, `Manual`) and freshness (`Last synced Xm ago`, stale warnings, MFA re-auth prompts). Never silently display stale balances as "live."

---

## 2. Target Personas

### Persona A: Primary Technical Owner ("Alex" — Individual Optimizer)
- **Profile:** Technically comfortable professional managing a diversified US financial footprint across retail banking (Chase, Stanford Federal Credit Union), modern fintech (Robinhood Banking & Brokerage/Crypto), major brokerages (Charles Schwab, Vanguard), and tax-advantaged accounts (HealthEquity HSA, my529).
- **Jobs to Be Done:**
  - See accurate, up-to-date net worth and portfolio allocation across all 8 institutions in one place.
  - Monitor investment holdings, asset mix, and cash reserves without logging into 8 separate portals.
  - Review monthly spending, catch unexpected charges/subscriptions, and verify credit card payments without transfer noise inflating expenses.
  - Keep sensitive financial records encrypted under personal control rather than in a SaaS vendor's database.

### Persona B: Partner / Co-Household Member ("Jordan" — Clarity-Focused Partner)
- **Profile:** Co-manages household finances and shared goals (joint checking/credit cards, 529 savings, combined net worth) but has low patience for technical setup, API keys, or manual CSV wrangling.
- **Jobs to Be Done:**
  - Open a clean, intuitive dashboard to see combined household cashflow, joint account balances, and progress toward shared goals.
  - Switch effortlessly between **Mine**, **Partner** (if shared), and **Household** views without mental math or double-counting joint accounts.
  - Optionally maintain personal discretionary accounts privately without turning off shared visibility.

### Persona C: Couple Together ("Monthly Financial Check-In")
- **Profile:** Alex & Jordan reviewing finances monthly/quarterly together.
- **Jobs to Be Done:**
  - Track combined net worth trajectory, monthly savings rate, and fixed vs. flexible spending.
  - Verify annual contribution progress across tax-advantaged buckets (HSA, 529, IRA/401k).
  - Reconcile shared expenses and spot portfolio drift across combined holdings.

---

## 3. Monarch Money-Inspired Capabilities

| Capability Domain | Monarch-Inspired Experience | Local-First Adaptation & Differentiation |
| :--- | :--- | :--- |
| **Command Center Dashboard** | Single home screen with Net Worth trend, Cash vs. Investments vs. Debt, recent transactions, and monthly spending pace. | Adds explicit **Sync Health strip**, per-source freshness indicators, and one-click **Privacy Blur Mode** (mask all dollar figures). |
| **Account Aggregation & Sync Health** | Automatic connections across banks, credit cards, brokerages, 529, and HSA with reconnect prompts. | **Provider-agnostic adapter layer** (supports primary + specialist aggregators per `@backend` findings) + built-in **CSV/OFX/manual fallback** for any institution with aggregator gaps. |
| **Net Worth & Balance Sheet** | Historical net worth chart (1M/3M/YTD/1Y/ALL), assets vs. liabilities breakdown, historical balance backfill. | Daily local balance snapshots + lossless historical CSV backfill so net worth history survives institution/aggregator switches. |
| **Investment Portfolio & Holdings** | Unified holdings list across all brokerages/IRAs/HSAs/529s, allocation by asset class & account type, daily price changes. | Default view surfaces **Holdings + Unrealized Gain/Loss** with drill-down for cost-basis/lot/allocation specifics; near-real-time market quote updates + **tax-treatment bucket view** (Taxable, Tax-Deferred, Tax-Free HSA/Roth/529, Cash, Crypto). |
| **Cashflow & Expense Tracking** | Clean unified transaction ledger, rules-based auto-categorization, merchant cleanup, split transactions, pending vs. posted handling. | Strict **transfer & credit card payment deduplication** across linked accounts; 100% local rule execution with zero external data leakage. |
| **Flex Budgeting & Goals** | Lightweight monthly cashflow & flexible spending targets (Fixed vs. Non-Monthly vs. Flexible) + savings goals. | Adds dedicated trackers for US tax-advantaged annual contribution limits (HSA, 529, IRA) alongside household savings goals. |
| **Couple / Household Mode** | Invite partner with separate login, shared visibility, and household rollups. | Granular per-account ownership (`Mine`, `Partner`, `Joint`) and visibility (`Private`, `Visible`, `Joint`) enforced at the data layer—zero double-counting. |

---

## 4. Phased Release Roadmap

```
v0.1 Foundation & Local Vault (Released)
  └──► v0.2 Aggregator Sync & Priority Institutions (Released)
         └──► v0.3 Portfolio, Net Worth & Expense Analytics (Released)
                └──► v0.4 Couple / Household Mode (Released)
                       └──► v0.5 Secure Remote Access (Released)
                              └──► v0.6 Account Editing, Custom Providers & Multi-Currency UX (Released)
                                     └──► v0.7 Household Demographics, CA MFJ Tax & Statement Attribution (Released)
                                            └──► v0.8 Future Net Worth Modeling & Agent Advisor (Released)
                                                   └──► v0.9 Input Craft & Financial UI Primitives (Released)
                                                          └──► v0.10 Rich Partner Profiles, Avatars & Owner Clarity (Released)
                                                                 └──► v0.11 Universal Statement Scanner, Watch-Folder, Real Paystub Parser & Cashflow Modeler (Released)
                                                                        └──► v0.12 Cashflow-Fed Forecast, US Fed SCF Benchmarks & Functional Advisor (Released)
                                                                               └──► v0.13 Spatial UKG Paystub Engine, Drag-Drop Upload, Editable Milestones & Wealth History (Released)
                                                                                      └──► v0.14 Unified Versioned Documents Vault, Notes & Local Encrypted RAG (Released)
                                                                                             └──► v1.0.0 Flagship Executive Command Center (Released)
                                                                                                    └──► v1.1.0 Batch Document Upload & Multi-Format Auto-Classify (Released)
                                                                                                           └──► v1.2.0 Automagic Document Auto-Feed, Pending Actions & 12-Mo Calendar
                                                                                                                  └──► v1.2.1 Lag-Free Navigation & Zero-Jitter Scope Switching (Released)
                                                                                                                         └──► v1.3.0–v3.5.0 Annual Calendar, Goals, Tax/50-State Engine, Native macOS App & Local LLM (Released)
                                                                                                                                └──► v3.6.0 SQLCipher Alembic, Monolith Splits, Static-Only PWA & Mobile Polish
```

### v0.1 — Foundation & Local Vault
**Goal:** Deliver a rock-solid, secure local financial vault and working manual/import-driven dashboard that can immediately ingest all 8 priority institutions.
- Encrypted local database & vault lock/unlock workflow (P0 security baseline).
- Canonical data model supporting institutions, accounts, holdings, transactions, daily balance snapshots, and **couple ownership/visibility fields** (UI hidden until v0.4).
- Institution-aware CSV/OFX/QFX import pipeline with preview, deduplication, and batch rollback.
- Manual balance/holdings snapshot entry (for instant Day-1 tracking and long-term fallback).
- Core read/manage UI: Accounts overview, unified Transaction Ledger (search/filter/categorize/mark transfer), basic Net Worth & Holdings summary, Privacy Blur toggle, full local backup/export.

### v0.2 — Aggregator Sync & Priority Institutions
**Goal:** Automate data ingestion across the 8 priority institutions with **seamless onboarding, non-flaky connections, ideally $0/mo, and zero developer-key friction**, transparent sync health, graceful fallbacks, and real-time portfolio valuation.
- **Connector Architecture (`ADR-002` v2 — `$0 / Zero-Dev-Key` Primary + Optional SimpleFIN Upgrade):**
  - **Primary (`$0/mo`, zero dev keys):** **Interactive Browser-Assisted Session Sync** (user completes login + MFA once in a local headed browser window; zero passwords/TOTP stored; encrypted session state pulls CSV/OFX/balances 1–2×/day from residential IP into the idempotent pipeline — strong for `my529`, `HealthEquity`, `Stanford FCU`, `Vanguard`, `Schwab`, with 24h–14d re-auth prompts on `Robinhood`/`Chase`) + **`yfinance` / CoinGecko** ($0, zero dev keys, cached) for live portfolio valuation.
  - **Optional Non-Flaky Upgrade (`$1.50/mo` per partner, zero dev keys):** **SimpleFIN Bridge** (1-paste Setup Token) for `Chase` / `Stanford FCU` if periodic browser MFA re-logins feel inconvenient.
  - **Explicitly Rejected:** OFX Direct Connect (sunset at Chase/Schwab/Vanguard) and headless credential polling (violates `SEC-15`, blocked by Akamai/Turnstile/MFA, risks account lockouts).
  - **First-Class Manual CSV/OFX Importer + Manual Snapshots:** remains always-available fallback.
- Guided onboarding & connection flow for all **8 priority institutions**:
  1. **Stanford Federal Credit Union (Stanford FCU / SFCU)** *(confirmed by user)*
  2. Robinhood Banking (Cash / Banking / Gold Card)
  3. Robinhood App (Brokerage / IRA / Crypto)
  4. Charles Schwab
  5. Vanguard
  6. my529 (Utah 529)
  7. HealthEquity (HSA)
  8. Chase
- **Portfolio Default View:** Unified Holdings + **Unrealized Gain/Loss** (with drill-down detailed view for cost-basis, lot, and allocation specifics).
- **Couple Defaults Update:** Newly added accounts default to **`household` (Shared by default)** with per-account `private` opt-out; `shared` accounts excluded from individual `Mine`/`Partner` views.
- Scheduled background sync + on-demand manual refresh + incremental transaction syncing + institution quirk guards.
- Sync Health dashboard: connection status, `last_synced_at`, staleness badges, MFA/OAuth re-auth recovery flows.
- Cross-source reconciliation (smoothly linking v0.1 imported history to v0.2 live feeds without duplicates).
- Automated internal transfer & credit card payment matching.
- **Decoupled Real-Time Market Quote Service**: multiplies synced share/crypto quantities by live market quotes for real-time portfolio & net worth tracking without triggering bank/broker rate limits or MFA lockouts.

### v0.3 — Portfolio, Net Worth & Expense Analytics
**Goal:** Reach Monarch Money-level analytical clarity for wealth building and cashflow management.
- Interactive Net Worth history (1M / 3M / YTD / 1Y / ALL) with asset/liability drilldowns and milestone annotations.
- Portfolio Analytics: allocation by asset class (US Equity, Intl, Bonds, Cash, Crypto), institution, and tax bucket (Taxable / Tax-Deferred / Tax-Free); unrealized gain/loss, dividend/income tracking, and concentration views.
- Cashflow & Spending Analytics: monthly income vs. expenses, savings rate, category trends, merchant breakdown, and cashflow visualization.
- Rules Engine: auto-categorization, merchant renaming, auto-tagging, and split transactions.
- Recurring Bills & Subscriptions detection + **Monarch-style Flex Budgeting** (Fixed, Non-Monthly, and Flexible "Safe to Spend" buckets — locked per `#70`).

### v0.4 — Couple / Household Mode
**Goal:** Enable two partners to manage shared and individual finances together cleanly and privately.
- Two-user household identity & authentication model (distinct credentials/profiles per partner).
- Per-account ownership & visibility controls:
  - **Shared / Household (Default for newly added accounts):** Visible to both partners in **Combined Household** view; counted **once** and **excluded from individual `Mine` / `Partner` views** (no 50/50 split clutter).
  - **Individual — Visible:** Owned by one partner (`household` visibility), visible in `Mine`/`Partner` and included in `Combined Household` totals.
  - **Individual — Private (Opt-out per account):** Strictly excluded from the other partner's queries, views, and `Combined Household` totals (zero private-balance inference leakage, aligned with `sec-eng` `SEC-23`–`SEC-27`).
- Global perspective switcher: **Mine** | **Partner** (shared view) | **Combined Household**.
- Shared expense tagging, monthly household cashflow split/settlement summary, and shared savings/529 goals.
- Audit log for permission/visibility changes.

### v0.5 — Secure Remote Access (Windows 10 + Docker Desktop WSL2 + Tailscale Serve)
**Goal:** Provide safe, convenient access outside the local network (for both partners and mobile browsers) on the user's **Windows 10 home server + Docker + Tailscale** setup without compromising the security posture.
- **Target Production Deployment (`ADR-004` locked per `#70`/`#92`):** **Windows 10 (Docker Desktop / WSL2)** (Docker Compose + SQLCipher volume + automated encrypted backups) + **Tailscale Serve (HTTPS over tailnet)** — zero raw public port exposure.
- Hardened remote authentication: Passkey/WebAuthn + TOTP MFA, short-lived sessions, device/session revocation, rate limiting, and TLS enforcement.
- Mobile-responsive / PWA polish for quick expense checks, receipt categorization, and net worth glances on the go.
- Automated encrypted off-device backups.

### v0.6 — Account Editing, Custom Providers, Multi-Currency & Input Polish
**Goal:** Eliminate day-to-day friction when managing accounts beyond the initial 8 priority institutions, handling non-USD accounts, and editing/removing entries.
- **Edit & Remove Accounts:** Full account editing (`name`, `institution_id`/custom provider, `account_class`/type, `currency`, current balance, `visibility`, `ownership_scope`) and owner-only account deletion (`DELETE /api/v1/accounts/{id}`) with confirmation, clean cascade, and `audit_logs` entry.
- **Other / Custom Providers:** Add accounts and connections for institutions beyond the top 8 (`custom` / `"Other Institution"` with user-entered `institution_name`, generated monogram badge, currency, and manual/CSV/OFX/SimpleFIN support).
- **Multi-Currency Support:** Per-account non-USD currencies (`USD`, `CAD`, `EUR`, `GBP`, `INR`, `JPY`, etc.) formatted via `Intl.NumberFormat(locale, { currency })` with clean Net Worth / Accounts display (per-currency subtotals and/or FX conversion).
- **High-Contrast & Frictionless Amount Input UX:** High-contrast input text (`text-slate-900` in light mode, proper contrast in dark mode), whole-unit/integer amount inputs by default (no forced `.00` decimals unless `.` is typed), and auto-clearing `"0"`/`"0.00"` on focus.

### v0.7 — Household Demographics, CA MFJ Tax Estimator & Capital-vs-Growth Attribution
**Goal:** Give couples tax-year clarity and true investment performance attribution (separating new cash contributions from market returns).
- **Partner Ages & Dependents:** Household/Settings configuration for partner ages/birth years and dependents (unlocking age-indexed retirement, 529, and projection milestones in `v0.8`).
- **Paystub / W-2 / YTD PDF Ingestion & Quarterly Tax Liability Estimator:**
  - Per-partner ingestion of latest paystubs, W-2s, and YTD income/withholding summaries (local PDF parsing + manual entry/override fallback, zero external document upload).
  - **Married Filing Jointly (MFJ) in California (CA)** tax profile calculating estimated Federal + CA annual tax liability, total YTD withholding, and **quarterly estimated tax due / safe-harbor** guidance.
- **Portfolio Document Ingestion (Capital Inflows vs. Organic Growth):**
  - Statement/PDF ingestion alongside synced/imported activity to separate **net capital inflows (contributions/deposits − withdrawals)** from **organic market growth rate** (time-weighted / money-weighted return clarity).

### v0.8 — Future Net Worth Modeling & Agent-Driven Financial Recommendations
**Goal:** Turn historical & current household wealth data into forward-looking projections and actionable, privacy-preserving intelligence.
- **Future Net Worth Modeling & Visual Milestones:**
  - Interactive projection chart driven by per-account expected growth rates, recurring savings/contribution assumptions, and partner/dependent ages.
  - Visual timeline milestones (e.g., target retirement age, dependent college/529 horizon, home purchase/payoff, FI target) with scenario sliders.
- **Agent-Driven Financial Recommendations:**
  - Decomposable `.agent/skills/` + in-app **strictly read-only** financial advisor surfacing personalized insights across portfolio allocation/rebalancing, CA MFJ tax optimization (withholding/safe-harbor, HSA/529/IRA headroom), idle cash drag, and Flex Budget spending trends.

### v0.9 — Input Craft & Financial UI Primitives
**Goal:** Eliminate numeric/currency input friction and standardize high-contrast, accessible form controls across the entire application.
- Standardized `CurrencyInput` (comma-formatted whole-unit/decimal entry, focus-clear `"0"`), `NumberInput`, `TextInput`, `Select`, `Button`, and `SegmentedControl` primitives across Vault, Accounts, Portfolio, Cashflow, Tax, and Household flows.

### v0.10 — Rich Partner Profiles, Avatars & Owner Clarity
**Goal:** Personalize couple collaboration with real partner names, custom avatars, employment context, and clear account ownership attribution.
- **`"Member"` Name Sync Fix:** Automatically sync `display_name`, `role`, and `avatar_color` from `users` into `vault.key.json` on unlock and profile updates.
- **Rich Partner Profiles:** Editable `display_name`, safe base64 PNG/JPEG/WebP `avatar_data_url` (`<= 512 KB`, magic-byte validated, no SVG), `avatar_color`, `employment_status`, `employer_name`, `job_title`, `annual_compensation_minor`, `target_retirement_age`, and `notes`.
- **Accounts Owner Clarity:** Account cards/rows display owner avatar + name (and overlapping partner avatars + `"Joint · Partner A & Partner B"` for shared accounts) plus an Owner filter pill.

### v0.11 — Universal Statement Scanner, Watch-Folder, Real Paystub Parser & Cashflow Modeler
**Goal:** Replace brittle live-scrape dependencies with effortless, real-time local statement PDF/CSV/OFX ingestion, accurate Workday/Google paystub parsing, and a complete household cashflow modeler.
- **Universal Statement PDF/CSV/OFX Smart Scanner:** Table-aware local `pdfplumber` + CSV/OFX parser (`<= 10 MB`, `<= 25 pages`) supporting **Bank statements**, **Credit/Debit card statements**, and **Portfolio/Brokerage/401k/HSA/529 statements**, with full extracted-row preview before commit.
- **Local Watch-Folder Real-Time Scanner:** Watches a user-configured local folder (default `~/FinInbox`, strict path-traversal protection) for newly dropped PDF/CSV/OFX files and emits `inbox.updated` SSE events for 1-click review & capture.
- **Real Workday/Google/ADP/Gusto Tabular Paystub PDF Parser:** Table-aware `Current | YTD` extraction (`Gross Pay`, `Federal Withholding`, `CA State Tax`, `401(k)`, `HSA`, `GSU/RSU/Bonus`, `Net Pay`, `Pay Date`) with an **"Extracted from PDF" confirmation panel** on the Tax page.
- **Full Cashflow Modeler:** Structured `income_streams[]` (auto-seeded from paystubs/profiles), `fixed_expenses[]`, `everyday_expenses` (`low` / `typical` / `high` range), and `sporadic_buckets[]` (annual amortized reserves), computing `projected_monthly_savings_minor` (low / typical / high) and `savings_rate_bps` to feed Forecast directly.

### v0.12 — Cashflow-Fed Forecast, US Fed SCF Benchmarks & Functional Advisor
**Goal:** Connect household cashflow directly to long-term wealth projections, add credible US population benchmarks, and deliver an actionable Financial Health & Advisor experience.
- **Cashflow-Fed Simplified Slider Forecast:** Directly consumes `v0.11` projected monthly savings (`low` / `typical` / `high`) with intuitive growth/contribution sliders.
- **US Fed SCF Population Benchmarks & Engaging Milestones:** Contextualizes household net worth trajectory against US Federal Reserve Survey of Consumer Finances (SCF) age/household benchmarks and interactive life milestones.
- **Functional Financial Health & Advisor Tab:** Actionable, strictly read-only recommendations grounded in live household cashflow, CA MFJ tax withholding, portfolio allocation, and net worth milestones.

### v0.13 — Spatial UKG Paystub Engine, Drag-Drop Upload, Editable Milestones & Wealth History
**Goal:** Handle real multi-column Google UKG YTD paystub PDFs accurately, streamline document drop UX, and unlock editable milestones & historical wealth growth tracking.
- **Spatial / Table-First Multi-Column PDF Parser:** Section-scoped `pdfplumber` `extract_tables()` with wrapped-cell & hyphen normalization across `Earnings`, `Deductions (EE/ER)`, and `Taxes`.
- **Full Google UKG YTD Paystub Modeling:** Captures `ER 401(k) Match`, `Mega Backdoor After-Tax 401(k)`, `Sec 125 Health/FSA`, `RSU/GSU` & `Class C Offset`, `CA Voluntary Plan EE`, and `Qualified Overtime/Tip Wages`.
- **UX & Wealth Tracking:** HTML5 drag-and-drop `<FileDropzone>`, inline editable milestones on Forecast, and `3M–ALL` historical net worth growth (`CAGR` + YoY growth + historical point backfill).

### v0.14 — Unified Versioned Documents Vault, Notes & Local Encrypted RAG
**Goal:** Give households a searchable, versioned document vault where every uploaded statement, paystub, or tax return—and user annotations—feeds local-only RAG Q&A and Advisor context.
- **Unified `Documents` Tab & Category Buckets:** Organizes `Paystubs & W-2s`, `Tax Returns`, `Bank & Card Statements`, `Portfolio Statements`, `Insurance & Benefits`, and `Other`, auto-registering Tax & Portfolio uploads.
- **Dated Version History & Notes/Directives:** Groups documents by `series_key` (`v1`, `v2`, `v3`) and lets users attach tagged notes (`Tax Hint`, `Cashflow Hint`, `Forecast Hint`, `Ignore Item`).
- **100% Local Encrypted RAG (`BM25` + Boosted User Notes):** Searches and synthesizes cited answers across SQLCipher `document_chunks` with zero external LLM/embedding calls and strict `ViewerContext` `private` isolation, surfaced in both `Documents` and `Advisor`.

### v1.0.0 — Flagship Executive Command Center (Alphanso.ai + Monarch Money Synthesis)
**Goal:** Unify Fin's `v0.1`–`v0.14` capabilities into an executive-grade, local-first personal & couple wealth command center (detailed in [docs/product/v1.0-vision-synthesis.md](./v1.0-vision-synthesis.md)).
- **Grouped Sidebar & Personalized Header (`AppShell`):** Grouped `Primary` / `Services` / `Accounts` navigation, `Welcome <Name>`, compact `Individual | Household` icon toggle, `Account +` CTA, and circular `<MemberAvatar>`.
- **Executive 2-Column Dashboard (`OverviewPage`):**
  - *Main Column:* Net Worth Hero Card (inline green `Assets` / red `Liabilities`, `% change` pill, gradient area chart, `1W–ALL`), Twin 180° Semi-Circle Arc Allocation Gauges (`Allocation by Asset type` + `Allocation by Account type`), Federal | State (`CA`) Taxes Card (2×2 grid + `Balance due` + calendar date tile), and 3-Level Pastel Gradient Cash Flow Sankey (`Include transfers` default OFF).
  - *Right Rail:* Advisor Spotlight Carousel (top 3 actionable recommendations + CTAs) and My Events / Upcoming Deadlines (IRS/FTB quarterly due dates, Forecast milestones, stale sync/statement reminders).
- **Widget Reuse:** Taxes Card on `TaxPage`, Twin 180° Arc Gauges on `PortfolioPage`, and 3-Level Pastel Sankey on `CashflowPage`.

### v1.1.0 — Batch Document Upload & Multi-Format Auto-Classify
**Goal:** Allow dropping multiple statements/paystubs at once with automatic category classification and per-file fault isolation.

### v1.2.0 – v1.2.1 — Automagic Document Auto-Feed, Pending Actions & Lag-Free Navigation
**Goal:** Turn document uploads into automatic updates across Tax, Cashflow, Portfolio, and Transactions, surface missing household expectations as Pending Actions, and eliminate tab/scope switch jitter.
- **Automagic Pipeline:** `paystubs_w2` auto-feeds `Tax` + `Cashflow` W-2 income; `portfolio_statements` & `bank_credit_statements` auto-link or create `Pending Actions` clarifications; completeness validator checks housing, living expenses, childcare, etc.
- **12-Month Rolling Tax & Financial Calendar API:** Quarterly IRS/FTB dates, Tax Filing, FBAR (`Apr 15`/`Oct 15`), Benefits Open Enrollment (`Nov 1`), Year-End Review (`Dec 15`), and `<= 365d` milestones.
- **Lag-Free Navigation (`v1.2.1`):** `keepPreviousData` on scoped queries, scope-switch without wiping Query cache, `React.lazy` + nav prefetching, reserved `min-h` layout stability, debounced SSE invalidation, and memoized charts.

### v1.3.0 — Annual Financial Calendar, Quantified Goals, Insurance & Estate, Strategies Explorer
**Goal:** Complete the Alphanso.ai-inspired full-year wealth, protection, and strategy planning suite (detailed in [docs/product/v1.3-requirements.md](./v1.3-requirements.md)).
- **12-Month Jan–Dec Calendar View:** Interactive full-year calendar combining tax/FBAR/open-enrollment events, `<= 365d` milestones, insurance renewals, and custom reminders.
- **Quantified Annual Goals:** Auto-tracked statutory limits (`401(k)`, `Mega Backdoor`, `HSA`, `IRA`, `529`) + custom household savings goals.
- **Insurance & Estate Trackers:** Policy coverage & renewal tracking (`Term Life`, `Disability`, `Umbrella`, etc.) + estate readiness checklist (`Will`, `Trust`, `Beneficiaries`, `POA`, `Healthcare Directive`) linked to Documents Vault.
- **Wealth Strategies Explorer:** Local, data-grounded playbooks (`Mega Backdoor Roth`, `Backdoor Roth`, `HSA CA Taxability`, `CA MFJ Safe-Harbor`, `TLH`, `Idle Cash`) with estimated impact and status tracking.

### v2.0 – v3.5.0 — Quantitative Wealth Engine, Native macOS App, 50-State Tax & Local LLM (Released)
- **Quantitative & Tax Engine:** 50-state + DC + `NONE` & 5-filing-status tax tables, whole-dollar Form 1040/540 packet sub-document parsing, TWRR/XIRR, cross-partner wash-sale TLH, 500-path Monte Carlo, and balanced Sankey conservation.
- **Sovereign Distribution & AI:** Encrypted `.finbackup` archives, native macOS `.app`/`.dmg` packaging, local `fin-mcp`, and loopback-only Local LLM manager (`gemma3:4b` default).

### v3.6.0 — SQLCipher Alembic, Monolith Splits, Static-Only PWA & Mobile Polish
**Goal:** Execute `ADR-005` Phase 1 (installable static-only PWA + mobile polish) and `ADR-006` (SQLCipher-safe Alembic baseline + monolith modularization) — detailed in [docs/product/v3.6-tickets.md](./v3.6-tickets.md).
- **Backend (`ADR-006`):** `alembic/` baseline (`render_as_batch=True`, auto-stamping `schema_migrations` on unlocked SQLCipher `conn`) + splitting `cashflow_service.py` and `document_pipeline.py`.
- **Frontend (`ADR-005` & `ADR-006`):** Installable PWA manifest + static-asset-only Service Worker (`Cache-Control: no-store` strictly respected on `/api/*`), mobile responsive polish, and `demo-api.ts` modularization.

---

## 5. Key Product Tradeoffs & Decisions

| Decision Area | Choice Made | Tradeoff & Rationale |
| :--- | :--- | :--- |
| **Deployment Model** | **Local-first (v0.1–v0.4), Remote-ready (v0.5)** | Maximizes privacy, eliminates SaaS subscription lock-in and centralized breach risk. Accepts that remote/partner access waits until v0.5 (or requires local LAN/VPN) and the host device runs sync schedules. |
| **Aggregation Strategy** | **`$0 / Zero-Dev-Key` Interactive Browser-Assisted Session Sync + First-Class CSV/OFX (+ Optional `$1.50/mo` SimpleFIN Upgrade)** | `@backend`'s first-principles audit (`#76`) confirmed OFX Direct Connect is dead at major US institutions and headless password polling violates `SEC-15` and triggers bot-wall lockouts. Interactive browser-assisted session sync (user clears MFA once in a headed window; encrypted session state, zero passwords stored) delivers `$0/mo` automated pulls across all 8 institutions, with SimpleFIN Bridge (1-paste Setup Token, `$1.50/mo`) as an optional zero-dev-key upgrade for Chase/Stanford FCU. |
| **"Real-Time" Semantics** | **Decoupled Live Market Quotes + Gentle Scheduled/On-Demand Account Sync** | Aggregators rate-limit polling (e.g., SimpleFIN ≤24 calls/day; Vanguard/HealthEquity lock accounts on aggressive polling). Syncing share quantities 1–4×/day while refreshing market prices every 2–5 min during market hours delivers true real-time portfolio/net-worth movement safely, with explicit `last_synced_at` timestamps. |
| **Read-Only Access** | **Strict Read-Only (No Transfers/Trades/Payments)** | Eliminates catastrophic unauthorized money-movement risk. Users execute transfers/trades in their native institution apps; Fin is the intelligence and tracking layer. |
| **Couple Modeling Timing** | **Schema in v0.1, Multi-User UI in v0.4** | Avoids delaying v0.1–v0.3 for single-user value while ensuring v0.4 never requires a painful database migration or account re-linking. |
| **Budgeting Philosophy** | **Cashflow & Flex Budgeting (v0.3) over Strict Envelope Accounting** | Better aligns with Monarch Money's strength for wealth-focused individuals/couples who care primarily about net worth, savings rate, and category guardrails rather than assigning every dollar to an envelope. |

---

## 6. Sequencing & Dependency Rationale

1. **Foundation & Import Before Live Aggregators (v0.1 → v0.2):**
   - Aggregator approvals (e.g., Plaid Production/Limited Production review, OAuth institution quirks) and institution-specific edge cases can introduce external delays. Shipping the encrypted local vault, canonical ledger, and CSV/OFX import in v0.1 delivers immediate utility and guarantees a battle-tested fallback for any institution that resists live aggregation.
2. **Data Reliability Before Analytics (v0.2 → v0.3):**
   - Net worth charts, asset allocation, and spending trends are only trusted if transfer deduplication, pending/posted reconciliation, and multi-institution syncing are solid first.
3. **Authorization Boundaries Before Remote Exposure (v0.4 → v0.5):**
   - Couple/household visibility isolation (preventing horizontal privilege escalation between private partner accounts) must be thoroughly designed and verified locally before opening remote network access.
4. **Cross-Team Alignment Checkpoints:**
   - **Aggregator Strategy Aligned:** Synchronized with `@backend`'s `docs/engineering/backend-plan.md` (8-Institution Compatibility Matrix & `$0`/no-dev-key strategy) and `@sec-eng`'s `SEC-01`–`SEC-35` controls.
   - **Security Gates:** Each milestone (`v0.1`–`v0.14`) is gated by `@sec-eng`'s P0 security controls (including local-only PDF parsing, safe watch-folder path validation, magic-byte avatar validation, local-only RAG with zero external LLM calls, and strictly read-only advisor boundaries) and `@qa`'s release readiness criteria before release.
5. **Fast-Follow Sequencing (`v0.6` → `v0.14`):**
   - `v0.6`–`v0.12` delivered daily usability, CA MFJ tax, projections, input primitives, rich partner profiles, watch-folder statement ingestion, structured Cashflow Modeler, SCF benchmarks, and Financial Health Advisor.
   - `v0.13`–`v0.14` harden real-world multi-column PDF parsing and unify all household documents, version history, user directives, and local-only RAG into `Documents` and `Advisor`.
