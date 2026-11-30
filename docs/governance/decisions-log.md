# Governance & Decisions Log

**Owner:** Cross-Functional Director (`director`)
**Scope:** Personal & Couple Portfolio, Net Worth, and Expense Tracker (`.`)
**Last Updated:** 2026-11-27 11:24 PST

---

## 1. Governance & Decision Framework

The Cross-Functional Director (`director`) is the overall accountable entity for product coherence, architectural rigor, UX clarity, security posture, and release readiness across all disciplines (`pm`, `ux`, `tech-lead`, `sec-eng`, `backend`, `frontend`, `qa`, `pgm`).

### 1.1 Mandatory Director Approval Gates

No team member may proceed past a mandatory gate without formal `APPROVED` (or `APPROVED WITH CONDITIONS`) status recorded in Section 3 of this document.

| Gate / Decision Type | Required Inputs & Sign-offs | Blocking Effect |
|---|---|---|
| **Gate 1: Phase 1 Vision, UX, Architecture & Security** | Phase 1 docs from `pm`, `ux`, `tech-lead`, `sec-eng`, `backend`, `frontend`, `qa`, `pgm`; `@sec-eng` review of `@tech-lead` architecture; reconciled 8-institution aggregator plan. | Blocks all application code scaffolding in `backend/` and `frontend/` (Milestone 1 / v0.1 kickoff). |
| **Milestone Scope or Architecture Changes** | Written change proposal referencing affected ADRs, `mvp-requirements.md`, and `scrum-tracker.md`; `@sec-eng` input if attack surface changes. | Blocks implementation of unapproved scope pivots, stack changes, aggregator provider switches, or household data model changes. |
| **Security Exceptions & Risk Acceptances** | Written risk assessment from `@sec-eng` detailing blast radius, compensating controls, and expiration milestone. | Blocks shipping any feature that defers or weakens a P0 security control. |
| **Release Cut & Deployment Gate (Every Release: v0.1, v0.2, ...)** | `@qa` verification report (all financial invariants, tests, and visual checks passing), `@sec-eng` release-tier P0 security verification, `@tech-lead` release readiness/docs sync, `@pgm` updated `scrum-tracker.md`. | Blocks tagging, cutting, or deploying any release artifact. |
| **Local-to-Remote Exposure Gate (v0.5 / Remote Access)** | Completed remote threat model controls (Zero Trust tunnel/TLS, WebAuthn/MFA, session hardening, rate limiting) verified by `@sec-eng` and `@qa`. | Blocks exposing any application endpoint beyond `localhost` / loopback. |

### 1.2 Decision Status Definitions

- **`PROPOSED`**: Under active drafting or pending prerequisite deliverables.
- **`REVISION REQUESTED`**: Blocking gaps, contradictions, or unrealistic assumptions identified; specific owners notified with actionable feedback.
- **`APPROVED WITH CONDITIONS`**: Approved to proceed with explicit non-blocking follow-ups tracked in `scrum-tracker.md` before the next gate.
- **`APPROVED`**: Formally cleared to proceed.
- **`REJECTED`**: Disapproved; alternative approach required.
- **`SUPERSEDED`**: Replaced by a newer logged decision.

### 1.3 Cross-Functional Guardrails

1. **First-Principles Engineering**: Every stack, storage, sync, and math choice must be justified from first principles — exact fixed-point / integer-cent / Decimal arithmetic for all currency and share calculations (zero floating-point drift).
2. **Realism Over Wishful Thinking (Aggregators)**: Financial aggregator plans must reflect real-world personal/self-hosted access rules, pricing, OAuth vs. screen-scraping reliability, MFA friction, and explicit graceful fallbacks (CSV/OFX/QFX/manual) across all 8 priority institutions.
3. **Security-First Finance Posture**: Encrypted storage at rest, strict localhost binding initially, zero secrets in logs/browser storage/git, least-privilege read-only aggregator scopes, and strict partner account isolation in Couple/Household mode.
4. **Extensibility & Decomposability**: Pluggable connector interfaces, clean domain boundaries, living documentation updated alongside code, and reusable agentic workflows decomposed as skills under `.agent/skills/`.
5. **Strict Ownership Boundaries**: Each role writes only within its assigned directory; QA verifies independently without editing product code.

---

## 2. Gate 1 Review Criteria Checklist

All criteria below have been verified and satisfied as of **2026-11-25 20:14 PST**:

### A. Product Vision, Roadmap & MVP Requirements (`@pm`)
- [x] `docs/product/vision-and-roadmap.md` clearly defines individual + couple personas, Monarch Money-inspired capabilities, and phased releases (`v0.1` -> `v0.5`) with sensible sequencing.
- [x] `docs/product/mvp-requirements.md` specifies concrete, testable functional and non-functional requirements and acceptance criteria for `v0.1` and `v0.2`.
- [x] Graceful degradation paths (CSV/OFX/QFX/manual sync) are explicitly defined for institutions with aggregator/MFA limitations.
- [x] Open user questions (aggregator budget/account preferences, couple privacy defaults, and deployment preferences) are clearly documented (SFCU confirmed as **Stanford Federal Credit Union**).

### B. Aggregator Realism & 8-Institution Coverage (`@backend`, aligned with `@pm` & `@tech-lead`)
- [x] `docs/engineering/backend-plan.md` provides an evidence-backed evaluation of Plaid for personal/self-hosted use (legacy 100-item Dev sunset, Limited Prod blocking US OAuth, 10-Item Trial cap, 4–8+ wk LLC/OAuth vetting) vs. alternatives (SimpleFIN Bridge, SnapTrade, Teller, Schwab Direct API, statement imports).
- [x] Concrete **8-Institution Compatibility & Pitfall Matrix** covers all 8 priority institutions with realistic primary + fallback strategy:
  1. SFCU bank (**Stanford Federal Credit Union**, `sfcu.org` — confirmed by user)
  2. Robinhood bank (Cash/Banking via Coastal Community Bank)
  3. Robinhood app (Brokerage/IRA/Crypto)
  4. Charles Schwab
  5. Vanguard
  6. my529 (Utah 529)
  7. HealthEquity (HSA)
  8. Chase
- [x] Database schema, reconciliation/deduplication engine, and API contract plan are cohesive and use exact financial arithmetic (`*_minor` BIGINT + `Decimal`).

### C. UX Journeys & Design System (`@ux`)
- [x] `docs/ux/user-journeys.md` covers all 5 core flows: (a) local setup & vault unlock, (b) connecting 8 institutions + graceful fallback, (c) daily Net Worth & Portfolio command center, (d) Expense/Cashflow & Categorization review, (e) Couple/Household onboarding & Mine/Partner/Combined view switching without double-counting shared accounts.
- [x] Critical edge cases addressed: MFA re-auth, stale connection indicators, pending vs. posted transactions, duplicate/internal transfer handling.
- [x] `docs/ux/design-system.md` defines clear IA, clutter-free financial visualizations, accessible semantic tokens (gain/loss/neutral, light/dark), and trust/privacy controls (sync health badges, DOM-redacted Privacy Mode `⌘⇧P`).

### D. System Architecture, ADRs & Repo Standards (`@tech-lead`)
- [x] Git initialized in repository root (`.`) with security-hardened `.gitignore` (blocking `.env*`, `*.db`, `*.sqlite*`, `vault.key.json`, keys, certs, secrets — verified via `git check-ignore`) and clean `README.md`.
- [x] `docs/architecture/system-design.md` and ADRs (`adr-001` through `adr-004`) are justified from first principles.
- [x] Incorporates `@backend`'s aggregator findings and `@sec-eng`'s P0 security requirements without contradiction.
- [x] Extensible `InstitutionConnector` interface cleanly isolates provider adapters (aggregators + CSV/OFX/manual).
- [x] Reusable agentic workflow skills scaffolded under `.agent/skills/` (`add-institution-connector`, `security-audit`, `cut-release`, `update-architecture-docs`).

### E. Security Threat Model & P0 Controls (`@sec-eng`)
- [x] `docs/security/threat-model.md` covers STRIDE / attack surfaces for: local deployment, aggregator tokens/webhooks/blast radius, couple/household authorization (preventing horizontal privilege escalation on private accounts), and future remote access.
- [x] `docs/security/security-checklist.md` defines 35 concrete, testable P0/P1 controls gated by release tier (`SEC-01`–`SEC-35`).
- [x] `@sec-eng` formally reviewed `@tech-lead`'s architecture and `@backend`/`@frontend` plans; all 4 blocking security clarifications were resolved and signed off (`#35`).

### F. Frontend Engineering Plan (`@frontend`)
- [x] `docs/engineering/frontend-plan.md` aligns with `@ux`'s design system and `@tech-lead`'s backend/API contract (`?scope=`, `/api/v1/events/sync-stream`).
- [x] Client-side security posture enforced: zero sensitive tokens in `localStorage`/`sessionStorage`, `HttpOnly; SameSite=Strict` cookie/session model, strict CSP, XSS controls, DOM-level `<SensitiveValue>` privacy masking.
- [x] Unified account-linking wizard supports both aggregator flows and CSV/OFX/manual fallback; Household view-filter state avoids double-counting.

### G. QA & Verification Strategy (`@qa`)
- [x] `docs/qa/test-strategy.md` defines exact financial math and reconciliation invariants (Net Worth identity, holdings sum, idempotent sync deduplication, transfer netting, shared-account deduplication).
- [x] Covers aggregator sandbox/mocking + CSV/OFX golden test fixtures across the 8 priority institutions, `@sec-eng` `SEC-01`–`SEC-35` verification, visual UI verification rules (brain-dir screenshots), and an objective Release Readiness Pass/Fail Checklist.

### H. Program Tracking (`@pgm`)
- [x] `docs/program/scrum-tracker.md` is active with exact timestamps, prioritized Phase 1 items, Director Approval Gates table, and Recent Launches archive structure.

### I. Cross-Functional Alignment (Director Synthesis)
- [x] Zero unresolved contradictions across stack choices, aggregator recommendations, household ownership semantics, security controls, and v0.1–v0.2 milestone scope.

---

## 3. Formal Decisions Log

| Decision ID | Date (PST) | Gate / Topic | Status | Summary |
|---|---|---|---|---|
| **DEC-000** | 2026-11-25 | Governance Framework & Gate 1 Criteria | `APPROVED` | Established formal Director approval gates, decision states, cross-functional guardrails, and Gate 1 checklist. |
| **DEC-001** | 2026-11-25 | **Gate 1: Phase 1 Cross-Functional Approval** | `APPROVED` | Approved Phase 1 Vision, UX, Architecture (`ADR-001`–`004`), Security (`SEC-01`–`35`), Engineering Plans, and QA Strategy. Unlocked Milestone 1 (`v0.1` Foundation & Local Vault). |
| **DEC-002** | 2026-11-25 | **Release Gate `REL-v0.1` (`v0.1.0`)** | `APPROVED` | Approved `v0.1.0` (Foundation & Local Vault) release cut & git tag following `@sec-eng` (#57), `@qa` (#66), and `@ux` (#67) sign-offs. |
| **DEC-003** | 2026-11-25 | **Gate 2: `v0.2–v0.5` Revised Architecture & User-Locked Preferences** | `APPROVED` | Approved `$0`/zero-dev-key `LocalSessionSyncAdapter` + optional SimpleFIN (`ADR-002` v2), `household`-default + Joint-excluded Couple rules (`ADR-003` v2), Windows Server + Tailscale Serve (`ADR-004` v2), Portfolio Unrealized Gain/Loss default, and `v0.3` Flex Budgeting. |
| **DEC-004** | 2026-11-26 | **Release Gate `REL-v0.2` (`v0.2.0`)** | `APPROVED` | Approved `v0.2.0` (Zero-Cost & Hybrid Sync, Live Market Quotes, Holdings+Unrealized View & Couple Defaults) release cut & git tag following `@sec-eng` (#98), `@qa` (#99), and `@ux` (#100) sign-offs. |
| **DEC-005** | 2026-11-26 | **Release Gate `REL-v0.3` (`v0.3.0`)** | `APPROVED` | Approved `v0.3.0` (Monarch-Style Flex Budgeting, ReDoS-Safe Categorization Rules & Net Worth/Portfolio Analytics) release cut & git tag following `@sec-eng` (#110), `@qa` (#111), and `@ux` (#112) sign-offs. |
| **DEC-006** | 2026-11-26 | **Release Gate `REL-v0.4` (`v0.4.0`)** | `APPROVED` | Approved `v0.4.0` (Full Couple / Household Mode) release cut & git tag following `@sec-eng` (#122), `@qa` (#123), and `@ux` (#124) sign-offs. |
| **DEC-007** | 2026-11-26 | **Release Gate `REL-v0.5` (`v0.5.0`) & Remote Exposure Gate** | `APPROVED` | Approved `v0.5.0` (Windows 10 Docker Home Server + Tailscale Serve Remote Access & Encrypted Backups) release cut & git tag following `@sec-eng` (#134), `@qa` (#138), and `@ux` (#139) sign-offs. |
| **DEC-008** | 2026-11-26 | **Release Gate `REL-v0.5.1` (`v0.5.1` Hotfix)** | `APPROVED` | Approved `v0.5.1` (Real Playwright Headed Browser Session Capture & Read-Only Sync for Tier A `local_session`) hotfix release cut & git tag following `@sec-eng` (#150) and `@qa` (#151) sign-offs. |
| **DEC-009** | 2026-11-26 | **Release Gate `REL-v0.6` (`v0.6.0`) & Roadmap Extension (`v0.7–v0.8`)** | `APPROVED` | Approved `v0.6.0` (Edit/Delete Accounts, Custom Providers, Multi-Currency & High-Contrast Whole-Unit Input UX + LAN Security Cleanups) release cut & git tag following `@sec-eng` (#169), `@qa` (#170), and `@ux` (#171) sign-offs; noted `v0.7.0–v0.8.0` roadmap extension. |
| **DEC-010** | 2026-11-26 | **Release Gate `REL-v0.7` (`v0.7.0`)** | `APPROVED` | Approved `v0.7.0` (Partner/Dependent Ages, Local-Only Paystub/W-2 PDF Ingestion & CA MFJ Quarterly Tax Estimator, Portfolio Capital Inflows vs. Organic Growth) release cut & git tag following `@sec-eng` (#183), `@qa` (#185), and `@ux` (#187) sign-offs. |
| **DEC-011** | 2026-11-26 | **Release Gate `REL-v0.8` (`v0.8.0`)** | `APPROVED` | Approved `v0.8.0` (Future Net Worth Modeling with Visual Milestones & Strictly Local-Only 4-Pillar Financial Advisor) release cut & git tag following `@sec-eng` (#197), `@qa` (#198), and `@ux` (#199) sign-offs. |
| **DEC-012** | 2026-11-26 | **Release Gate `REL-v0.8.1` (`v0.8.1` Hotfix)** | `APPROVED` | Approved `v0.8.1` (Legacy-Vault Schema/NULL Backfill & Incomplete-Profile Robustness + React `ErrorBoundary` & Concurrency Hotfix) release cut & git tag following `@qa` (#214) sign-off. |
| **DEC-013** | 2026-11-26 | **Release Gate `REL-v0.9.0` (`v0.9.0`)** | `APPROVED` | Approved `v0.9.0` (Best-in-Class Data Input & Form UX Polish — `CurrencyInput`, `NumberInput`, `TextInput`, `Select`, `Button`, `SegmentedControl`) release cut & git tag following `@sec-eng` (#221), `@qa` (#227), and `@ux` (#228) sign-offs. |
| **DEC-014** | 2026-11-26 | **Release Gate `REL-v0.10.0` (`v0.10.0`)** | `APPROVED` | Approved `v0.10.0` (Rich Partner Profiles, Avatars, Account Owner Display & `"Member"` Name Sync Fix) release cut & git tag following `@sec-eng` (#232), `@qa` (#237), and `@ux` (#238) sign-offs. |
| **DEC-015** | 2026-11-26 | **Release Gate `REL-v0.11.0` (`v0.11.0`)** | `APPROVED` | Approved `v0.11.0` (Universal Statement PDF/CSV/OFX Scanner + Watch-Folder Inbox, Workday/Google Tabular Paystub Parser & Full Cashflow Modeler) release cut & git tag following `@sec-eng` (#248), `@qa` (#249), and `@ux` (#250) sign-offs. |
| **DEC-016** | 2026-11-26 | **Release Gate `REL-v0.12.0` (`v0.12.0`)** | `APPROVED` | Approved `v0.12.0` (Cashflow-Fed Simplified Slider Forecast, Federal Reserve SCF US Population Benchmarks, Engaging Milestones & 5-Pillar Financial Health Advisor) release cut & git tag following `@sec-eng` (#260), `@qa` (#261), and `@ux` (#262) sign-offs. |
| **DEC-017** | 2026-11-27 | **Release Gate `REL-v0.13.0` (`v0.13.0`)** | `APPROVED` | Approved `v0.13.0` (Google UKG Spatial Multi-Column PDF Parser, Component-Aware Tax Annualization + 2026 IRS Caps, Editable Milestones, Historical Wealth Growth & HTML5 `FileDropzone`) release cut & git tag following `@sec-eng` (#277), `@qa` (#278), and `@ux` (#280) sign-offs. |
| **DEC-018** | 2026-11-27 | **Release Gate `REL-v0.14.0` (`v0.14.0`)** | `APPROVED` | Approved `v0.14.0` (Encrypted Document Vault, Dated Versions, User Notes/Directives, Local BM25 RAG & Log-Hygiene Fixes) release cut & git tag following `@sec-eng` (#292), `@qa` (#293), and `@ux` (#294) sign-offs. |
| **DEC-019** | 2026-11-27 | **Release Gate `REL-v1.0.0` (`v1.0.0` Flagship Release)** | `APPROVED` | Approved flagship `v1.0.0` (Alphanso.ai + Monarch Money Wealth OS Synthesis, Grouped Sidebar & Personalized Header, Executive 2-Column Dashboard, Twin 180° Arc Gauges, Federal/State `CA` Taxes Card, 3-Level Pastel Sankey, Advisor Spotlight & My Events) release cut & git tag following `@sec-eng` (#304), `@qa` (#305), and `@ux` (#306) sign-offs. |
| **DEC-020** | 2026-11-27 | **Release Gate `REL-v1.0.1` (`v1.0.1` Visual Polish)** | `APPROVED` | Approved `v1.0.1` (Self-Hosted Emerald `F` SVG Favicon + Centered Unclipped Collapsed Sidebar `F` Logo) hotfix release cut & git tag following `@qa` (#314) and `@ux` (#315) sign-offs. |
| **DEC-021** | 2026-11-27 | **Release Gate `REL-v1.1.0` (`v1.1.0`)** | `APPROVED` | Approved `v1.1.0` (Batch Document Upload & Auto-Classification, Unified `#2563EB` Blue Favicon, URL-Synced Tab Persistence & Clickable Fin Brand Home) release cut & git tag following `@sec-eng` (#326), `@qa` (#329), and `@ux` (#330) sign-offs. |
| **DEC-022** | 2026-11-27 | **Release Gate `REL-v1.2.0` (`v1.2.0`)** | `APPROVED` | Approved `v1.2.0` (Automagic Document -> Tax/Cashflow/Portfolio Auto-Feed, Pending Actions & Household Expectation Validator, and 12-Month Rolling Financial/Tax/FBAR Calendar) release cut & git tag following `@sec-eng` (#340), `@qa` (#347), and `@ux` (#350) sign-offs. |
| **DEC-023** | 2026-11-27 | **Release Gate `REL-v1.2.1` (`v1.2.1` Hotfix)** | `APPROVED` | Approved `v1.2.1` (Seamless Tab & Scope-Switch Hotfix: `keepPreviousData`, `React.lazy` + hover prefetch, `React.memo` charts, debounced SSE, `CLS = 0`) release cut & git tag following `@sec-eng` (#356), `@qa` (#358), and `@ux` (#359) sign-offs. |
| **DEC-024** | 2026-11-27 | **Release Gate `REL-v1.3.0` (`v1.3.0`)** | `APPROVED` | Approved `v1.3.0` (12-Month Jan–Dec Financial Calendar, Quantified Annual Goals, Insurance & Estate Readiness, and Wealth Strategies Explorer) release cut & git tag following `@sec-eng` (#366), `@qa` (#369), and `@ux` (#370) sign-offs. |

---

### DEC-000: Establish Governance Framework & Gate 1 Criteria
- **Date:** 2026-11-25 20:04 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Rationale:** Establishes clear accountability, mandatory approval gates before implementation and every release cut, and objective Gate 1 criteria focused on financial accuracy, security rigor, and realistic aggregator coverage across the 8 priority institutions.
- **Impact:** All Phase 1 artifacts will be reviewed against Section 2 before unlocking `v0.1` implementation.

---

### DEC-001: Gate 1 Cross-Functional Approval & Milestone 1 (`v0.1`) Authorization
- **Date:** 2026-11-25 20:14 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Reviewed:**
  - `docs/product/vision-and-roadmap.md`, `docs/product/mvp-requirements.md` (`@pm`)
  - `docs/ux/user-journeys.md`, `docs/ux/design-system.md` (`@ux`)
  - `docs/architecture/system-design.md`, `adr-001`–`adr-004`, `.gitignore`, `README.md`, `.agent/skills/*` (`@tech-lead`)
  - `docs/security/threat-model.md`, `docs/security/security-checklist.md`, and Gate 1 Security Sign-Off (`@sec-eng`, `#35`)
  - `docs/engineering/backend-plan.md` (`@backend`), `docs/engineering/frontend-plan.md` (`@frontend`)
  - `docs/qa/test-strategy.md` (`@qa`), `docs/program/scrum-tracker.md` (`@pgm`)
- **Key Decisions Locked:**
  1. **Stack & Encrypted Local Vault (`ADR-001`)**: Python 3.12+ (`uv`), FastAPI, SQLAlchemy 2.0, SQLCipher (AES-256) with multi-slot `vault.key.json` (Argon2id + optional macOS Keychain DB-only unseal), React 19 + Vite 6 + strict TypeScript static SPA served same-origin on `127.0.0.1:8420`.
  2. **Exact Financial Arithmetic**: Signed 64-bit integer minor units (`*_minor` BIGINT) for fiat currency and `decimal.Decimal` (`*_decimal` TEXT, `ROUND_HALF_EVEN` at display/valuation) for share quantities and prices — zero IEEE-754 floats.
  3. **Hybrid Multi-Connector Aggregator Strategy (`ADR-002`)**: Avoid Plaid-only LLC/OAuth blockers for personal self-hosting. Use **SimpleFIN Bridge** ($1.50–$3.00/mo, Chase/Stanford FCU/Schwab Checking) + **SnapTrade** ($0, Schwab/Robinhood Brokerage/Vanguard) + optional **$0 Schwab Direct / Teller / BYOK Plaid** + first-class **CSV/OFX & Manual Snapshots** (`my529`, `HealthEquity`, `Robinhood Banking`) + decoupled real-time `MarketDataService`.
  4. **Couple/Household Data Model (`ADR-003`)**: `users`, `households`, `account_owners` (`split_bps`), `visibility = 'private'` default, `merged_into_account_id` joint dedup (restricted to `visibility = 'household'` pairs), `ViewerContext` SQL isolation returning uniform `404` on cross-user IDOR, and per-user SSE filtering.
  5. **Local-to-Remote Evolution (`ADR-004`)**: Loopback-only (`127.0.0.1`) in `v0.1–v0.4`, transitioning to Zero-Trust **Tailscale** (primary) or **Cloudflare Access** (alternative) in `v0.5` with fail-closed TLS/HSTS/WebAuthn+MFA/rate-limit/encrypted-backup gates.
- **Conditions / Pre-Implementation Notes:**
  - Install host prerequisites (`python@3.12`, `sqlcipher`, `uv`, `node` 22 LTS, `pnpm`, `gitleaks`) at Milestone 1 (`v0.1`) environment bootstrap.
  - None of the remaining open user questions (Section 4) block `v0.1` kickoff, as `v0.1` delivers the local encrypted vault, `private`-by-default couple-ready schema, and CSV/OFX/manual ingestion.
- **Impact:** Unlocks Milestone 1 (`v0.1` Foundation & Local Vault) scaffolding in `backend/`, `frontend/`, and `tests/`. `v0.1` release cut remains gated by `@qa`, `@sec-eng`, and `@director` approval (`REL-v0.1`).

---

### DEC-002: Release Gate `REL-v0.1` (`v0.1.0` — Foundation & Local Vault)
- **Date:** 2026-11-25 20:42 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#57`):** `APPROVED` across `SEC-01`–`SEC-12` and `SEC-24`–`SEC-26` (SQLCipher AES-256, multi-slot `vault.key.json` Argon2id + AES-256-GCM AAD, `127.0.0.1:8420` bind, Host/Origin/CSRF/CSP/`Cache-Control: no-store`, XXE-safe `defusedxml` OFX, formula-safe CSV, `<SensitiveValue>` DOM redaction, `ViewerContext` uniform `404` isolation, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks).
  - **QA Sign-Off (`@qa`, `#66`):** `APPROVED` — `make test-qa` (`23/23`), `make test-backend` (`8/8`), `make test-frontend` (`7/7`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `localStorage=[]`, `sessionStorage=[]`, 7 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#67`):** `APPROVED` — verified `frontend/src/` and all 7 live screenshots against `docs/ux/user-journeys.md` and `docs/ux/design-system.md`.
  - **Program Tracker (`@pgm`, `#68`):** `docs/program/scrum-tracker.md` updated (`2026-11-25 20:41:40 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.1.0` (following `.agent/skills/cut-release/SKILL.md`), publish release notes, and archive delivered Milestone 1 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-003: Gate 2 — `v0.2–v0.5` Revised Architecture & User-Locked Preferences
- **Date:** 2026-11-25 20:44 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - User-locked preferences (`#70`)
  - Product specs v1.2 (`@pm`, `#74`, `#79`), UX specs (`@ux`, `#75`), Backend `$0 / no-dev-key` analysis (`@backend`, `#76`), Frontend alignment (`@frontend`, `#78`)
  - Architecture v2 (`system-design.md`, `adr-002` v2, `adr-003` v2, `adr-004` v2 — `@tech-lead`, `#80`)
  - QA test strategy alignment (`@qa`, `#81`)
  - Security Threat Model/Checklist updates (`TM-AGG-07`, `TM-HH-02`, `TM-REM-01`, `SEC-12`, `SEC-15`, `SEC-25`, `SEC-28`) & Gate 2 Security Sign-Off (`@sec-eng`, `#82`)
- **Key Decisions Locked:**
  1. **Zero-Dev-Key / `$0` Primary Sync (`ADR-002` v2):** Rejected sunset OFX Direct Connect and flaky/insecure headless password polling (`SEC-15`). Approved **Tier A (`$0`, zero dev keys)**: `LocalSessionSyncAdapter` (interactive user-assisted headed login + MFA -> `VaultService` `AES-256-GCM` + AAD encrypted cookies, zero plaintext Chromium profiles/cookies on disk between syncs, strict `https://` institution domain allowlist, read-only actions, immediate MFA/CAPTCHA/`403`/`429` circuit breaker) + first-class **CSV/OFX** + `$0` `yfinance`/CoinGecko live market quotes. **Tier B (`$1.50/mo`, zero dev keys)**: Optional **SimpleFIN Bridge** upgrade for `Chase`/`Stanford FCU` if browser MFA re-logins feel annoying. **Tier C (`$0`, optional dev keys)**: `SnapTrade`/`Schwab Direct`/`Teller`/`Plaid` remain pluggable.
  2. **Couple Defaults (`ADR-003` v2):** Newly added accounts default to `visibility = 'household'` with 1-click `'private'` opt-out (retaining full `SEC-24`–`SEC-26` uniform `404` / aggregate / SSE / `TransferMatcher` / joint-dedup isolation); **Joint (`shared`) accounts excluded from individual `Mine`/`Partner` views** (Household view only).
  3. **Deployment Target (`ADR-004` v2):** **Windows Server** (isolated non-root Docker Compose, no Docker socket mount, strict Windows NTFS `icacls` ACLs on `FIN_DATA_DIR`) + **Tailscale Serve (`https://fin.<tailnet>.ts.net` -> `127.0.0.1:8420`)**.
  4. **Portfolio & Budgeting (`v0.2–v0.3`):** Portfolio default view = **Holdings + Unrealized Gain/Loss** (with drill-down); `v0.3` Cashflow = **Monarch-style Flex Budgeting** (Fixed, Non-Monthly, Flexible "Safe to Spend").
- **Impact:** Unlocks Milestone 2 (`v0.2`) implementation; all Gate 1 open user questions in Section 4 are now closed.

---

### DEC-004: Release Gate `REL-v0.2` (`v0.2.0` — Zero-Cost & Hybrid Sync, Live Quotes, Holdings+Unrealized & Couple Defaults)
- **Date:** 2026-11-26 15:44 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#98`):** `APPROVED` across `SEC-13`–`SEC-22` + `SEC-24`–`SEC-26` (HKDF-SHA256 + `AES-256-GCM` AAD token envelope, read-only scope validation, `LocalSessionSyncAdapter` ephemeral dir wipe + `allowed_domains` + circuit breaker, post-DNS SSRF blocking, `owner_user_id` isolation, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks). Non-blocking `v0.3` note: add Basic Auth URL regex to `logging.py` `_REDACT_PATTERNS`.
  - **QA Sign-Off (`@qa`, `#99`):** `APPROVED` — `make test-qa` (`33/33`), `make test-backend` (`12/12`), `make test-frontend` (`8/8`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 5 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#100`):** `APPROVED` — verified `#97` accessibility/copy polish and all 5 live `v0.2` screenshots against `docs/ux/`.
  - **Program Tracker (`@pgm`, `#101`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 15:43:29 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.2.0` (following `.agent/skills/cut-release/SKILL.md`), publish release notes, and archive delivered Milestone 2 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-005: Release Gate `REL-v0.3` (`v0.3.0` — Monarch-Style Flex Budgeting, Categorization Rules & Portfolio/Net Worth Analytics)
- **Date:** 2026-11-26 15:51 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#110`):** `APPROVED` — verified ReDoS-safe `categorization_rules` (`MAX_REGEX_LEN = 256`, nested-quantifier/backtracking rejection with `422`), `ViewerContext` couple isolation on Flex Budgeting and Rules, `#98` Basic Auth URL log redaction (`logging.py`), `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#111`):** `APPROVED` — `make test-qa` (`39/39`), `make test-backend` (`16/16`), `make test-frontend` (`10/10`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 4 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#112`):** `APPROVED` — verified `frontend/src/` (#108) and all 4 live `v0.3` screenshots against `docs/ux/`.
  - **Program Tracker (`@pgm`, `#113`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 15:50:24 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.3.0` (following `.agent/skills/cut-release/SKILL.md`), publish release notes, and archive delivered Milestone 3 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-006: Release Gate `REL-v0.4` (`v0.4.0` — Full Couple / Household Mode)
- **Date:** 2026-11-26 15:59 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#122`):** `APPROVED` across `SEC-23`–`SEC-27` (independent per-partner Argon2id DEK slots in `vault.key.json`, `actor.role == "owner"` partner enrollment, uniform `404` on cross-user private IDOR, `403` on non-owner `household` mutations, `visibility == "household"`-only `joint-candidates`, owner-only UI toggles, `SEC-27` cache purge on Lock/Switch, `gitleaks` 0 leaks, `pnpm audit` 0 Critical/High CVEs).
  - **QA Sign-Off (`@qa`, `#123`):** `APPROVED` — `make test-qa` (`40/40`), `make test-backend` (`17/17`), `make test-frontend` (`12/12`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#124`):** `APPROVED` — verified `frontend/src/` (#120) and all 3 live `v0.4` screenshots against `docs/ux/`.
  - **Program Tracker (`@pgm`, `#125`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 15:58:14 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.4.0` (following `.agent/skills/cut-release/SKILL.md`), publish release notes, and archive delivered Milestone 4 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-007: Release Gate `REL-v0.5` (`v0.5.0` — Windows 10 Docker Home Server + Tailscale Serve Remote Access & Encrypted Backups)
- **Date:** 2026-11-26 16:07 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#134`):** `APPROVED` across `SEC-28`–`SEC-35` (non-root `Dockerfile`, loopback-only `127.0.0.1:8420:8420` `docker-compose.yml` with `cap_drop: ALL`, `no-new-privileges`, `read_only: true`, zero Docker socket, fail-closed `validate_remote_config`, `Host`/`Origin` locked to `FIN_PUBLIC_ORIGIN`, `127.0.0.1`-only `X-Forwarded-*`, HSTS + `Secure` cookies, SHA-256 session tokens, IP + `user_id` sliding-window rate limiter `429`, `AES-256-GCM` `.finbackup` bundle & verify, `gitleaks` 0 leaks, `pnpm audit` 0 Critical/High CVEs).
  - **QA Sign-Off (`@qa`, `#138`):** `APPROVED` — `make test-qa` (`43/43`), `make test-backend` (`21/21`), `make test-frontend` (`13/13`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`#137` CSRF session-transition fix verified, `0` console/page/500 errors, `WEB_STORAGE_OK`, 2 full-window screenshots across `1440x900` and `390x844`).
  - **UX Sign-Off (`@ux`, `#139`):** `APPROVED` — verified `SettingsPage.tsx` (#132) and both live `v0.5` screenshots against `docs/ux/`.
  - **Program Tracker (`@pgm`, `#140`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 16:06:35 PST`).
- **Impact:** Satisfies the Local-to-Remote Exposure Gate (`DEC-000`) and authorizes `@tech-lead` and `@pgm` to cut and tag `v0.5.0` (following `.agent/skills/cut-release/SKILL.md`), publish release notes, and archive delivered Milestone 5 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-008: Release Gate `REL-v0.5.1` (`v0.5.1` Hotfix — Real Playwright Headed Browser Session Capture)
- **Date:** 2026-11-26 16:29 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#150`):** `APPROVED` (`SEC-15`, `SEC-13`, `SEC-11`) — verified `ephemeral_dir` cleanup and Playwright context close in `finally`, zero bank password/TOTP capture, strict `https://` + `allowed_domains` enforcement on login/post-login/cookies/fetch, read-only `httpx` `GET` (`follow_redirects=False`), `401`/`403`/`429` circuit breakers, `pip-audit` 0 CVEs with `playwright==1.65.2`, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#151`):** `APPROVED` — `make test-qa` (`43/43`), `make test-backend` (`22/22` including `test_default_connector_transport_headless_and_cookie_validation`), `make test-frontend` (`13/13` with `#147` 210s interactive MFA timeout & UI banner), `make security-scan` (`0` leaks).
  - **Program Tracker (`@pgm`, `#152`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 16:28:39 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.5.1` (following `.agent/skills/cut-release/SKILL.md`), update `CHANGELOG.md`, and archive delivered hotfix items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-009: Release Gate `REL-v0.6` (`v0.6.0` — Edit/Delete Accounts, Custom Providers, Multi-Currency & Input UX)
- **Date:** 2026-11-26 18:45 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#169`):** `APPROVED` (`SEC-01`, `SEC-04`, `SEC-08`, `SEC-10`–`SEC-12`, `SEC-24`–`SEC-26`, `SEC-28`) — verified Part 1 LAN cleanups (`5c2cf5c`: `${FIN_DOCKER_BIND:-127.0.0.1}:8420:8420`, `127.0.0.1` defaults, gated cross-platform `_lan_addresses()`), owner-only `PATCH`/`DELETE /api/v1/accounts/{id}` (`404`/`403` isolation, cascade & un-suppress, `audit_logs`), `gitleaks` 0 leaks, `pnpm audit` 0 Critical/High CVEs.
  - **QA Sign-Off (`@qa`, `#170`):** `APPROVED` — `make test-qa` (`45/45`), `make test-backend` (`24/24`), `make test-frontend` (`15/15`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#171`):** `APPROVED` — verified `frontend/src/` (#168) and all 3 live `v0.6.0` screenshots against `docs/ux/user-journeys.md` §4.1 and `docs/ux/design-system.md` §5.6.
  - **Roadmap Extension (`@pm` `#160`, `@ux` `#164`):** `v0.7.0` (Partner Ages/Dependents, Paystub/W-2/YTD PDF Ingestion & CA MFJ Quarterly Tax Estimator, Portfolio Capital Inflows vs. Organic Growth) and `v0.8.0` (Future Net Worth Modeling & Visual Milestones, Agent-Driven Financial Recommendations) incorporated into `vision-and-roadmap.md`, `docs/ux/`, and `scrum-tracker.md`.
  - **Program Tracker (`@pgm`, `#172`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 18:44:36 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.6.0` (following `.agent/skills/cut-release/SKILL.md`), update `CHANGELOG.md`, and archive delivered Milestone 6 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-010: Release Gate `REL-v0.7` (`v0.7.0` — Partner/Dependent Ages, CA MFJ Quarterly Tax Estimator & Portfolio Inflows vs. Growth)
- **Date:** 2026-11-26 18:53 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#183`):** `APPROVED` — verified hardened local-only `pypdf` PDF parsing (`<= 10 MB`, `%PDF-` magic bytes, `<= 25 pages`, zero external network calls/JS execution/raw PDF persistence), `ViewerContext` isolation across `tax`, `portfolio/documents`, and `household/demographics`, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#185`):** `APPROVED` — `make test-qa` (`47/47`), `make test-backend` (`26/26`), `make test-frontend` (`16/16`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#187`):** `APPROVED` — verified `frontend/src/` (#180) and all 3 live `v0.7.0` screenshots against `docs/ux/user-journeys.md` §4.2 and `docs/ux/design-system.md`.
  - **Program Tracker (`@pgm`, `#188`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 18:52:12 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.7.0` (following `.agent/skills/cut-release/SKILL.md`), update `CHANGELOG.md`, and archive delivered Milestone 7 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-011: Release Gate `REL-v0.8` (`v0.8.0` — Future Net Worth Modeling, Visual Milestones & Local 4-Pillar Advisor)
- **Date:** 2026-11-26 19:00 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#197`):** `APPROVED` — verified strictly local-only, read-only execution inside the SQLCipher process (`ZERO_EXTERNAL_CALLS`, zero LLM/PII exfiltration), `ViewerContext` isolation (`scoped_accounts_stmt`) across projections and advisor, `(household_id, user_id)` scoping on `AdvisorDismissal`, `audit_logs` on milestone/dismiss mutations, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#198`):** `APPROVED` — `make test-qa` (`49/49`), `make test-backend` (`28/28`), `make test-frontend` (`17/17`), `make security-scan` (`0` leaks), plus live Playwright E2E & visual verification on `127.0.0.1:8420` (`0` console errors, `0` page errors, `0` HTTP 500s, `WEB_STORAGE_OK`, 2 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#199`):** `APPROVED` — verified `ForecastPage.tsx` & `AdvisorPage.tsx` (#195) and both live `v0.8.0` screenshots against `docs/ux/user-journeys.md` §4.3 and `docs/ux/design-system.md`.
  - **Program Tracker (`@pgm`, `#200`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 18:59:29 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.8.0` (following `.agent/skills/cut-release/SKILL.md`), update `CHANGELOG.md`, and archive delivered Milestone 8 items under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-012: Release Gate `REL-v0.8.1` (`v0.8.1` Hotfix — Legacy-Vault & Incomplete-Profile Robustness)
- **Date:** 2026-11-26 20:26 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Backend & Frontend Fixes (`#207`, `#211`, `#212`, `#213`):** Idempotent `ensure_schema` NULL backfills (`migrate.py`), atomic `on_conflict_do_nothing` in `projection_service.py` / `tax_service.py`, null-safe reads and explicit `needs_setup` responses across tax/forecast/advisor/portfolio, top-level & per-route React `ErrorBoundary`, `Number.isFinite` formatting guards, and graceful `needs_setup` UI states.
  - **QA Sign-Off (`@qa`, `#214`):** `APPROVED` — `make test-qa` (`50/50`, including `tests/invariants/test_v081_hostile_legacy_vault.py`), `make test-backend` (`31/31`), `make test-frontend` (`18/18`), `make security-scan` (`gitleaks` 0 leaks), plus hostile legacy Playwright & 3-scope API sweep across all 10 nav pages and 46 `/api/v1/*` calls on a real `v0.1.0` vault copy (`0` HTTP 500s, `0` 4xxs, `0` console/page errors, `0` `NaN`/`Infinity` or blank screens).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to commit, bump/tag `v0.8.1`, update `CHANGELOG.md`, and archive `v0.8.1` under **Recent Launches** in `docs/program/scrum-tracker.md`.

---

### DEC-013: Release Gate `REL-v0.9.0` (`v0.9.0` — Best-in-Class Data Input & Form UX Polish)
- **Date:** 2026-11-26 20:37 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#221`):** `APPROVED` (`SEC-07`, `SEC-08`, `SEC-10`, `SEC-11`) — zero `dangerouslySetInnerHTML`/`innerHTML`/`eval`, zero `sessionStorage` or secret `localStorage` usage, CSP-compatible static build, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#227`):** `APPROVED` — `make test-qa` (`50/50`), `make test-backend` (`33/33`), `make test-frontend` (`20/20`), `make security-scan` (`0` leaks), plus live Playwright E2E verifying `CurrencyInput` live comma grouping (`125,000`, `25,000`, `500,000`) & exact minor-unit persistence across QuickAdd, Tax, and Forecast (`0` console/page/500 errors, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#228`):** `APPROVED` — verified `frontend/src/components/ui/` primitives, upgraded forms (#220), and all 3 live `v0.9.0` screenshots against `docs/ux/design-system.md` §5.7.
  - **Program Tracker (`@pgm`, `#229`):** `docs/program/scrum-tracker.md` updated (`2026-11-26 20:36:59 PST`).
- **Impact:** Authorizes `@tech-lead` and `@pgm` to cut and tag `v0.9.0` (following `.agent/skills/cut-release/SKILL.md`), update `CHANGELOG.md`, and archive delivered Milestone 9 items under **Recent Launches** in `docs/program/scrum-tracker.md`. Clears `@frontend` to proceed into `v0.10.0` immediately after `v0.9.0` is cut.

---

### DEC-014: Release Gate `REL-v0.10.0` (`v0.10.0` — Rich Partner Profiles, Avatars, Account Owner Display & `"Member"` Name Sync Fix)
- **Date:** 2026-11-26 20:43 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#232`):** `APPROVED` (`SEC-10`, `SEC-26`, `SEC-12`, `SEC-08`, `SEC-11`, `SEC-01`) — PNG/JPEG/WebP magic-byte & `<= 512 KB` avatar validation rejecting SVG (`422`), strict self-edit `PATCH /api/v1/household/members/{user_id}/profile` (`403` on cross-user), `audit_logs`, zero `dangerouslySetInnerHTML`/`localStorage` secrets, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#237`):** `APPROVED` — `make test-qa` (`53/53`, including `tests/invariants/test_v010_profiles_avatars_and_sync.py`), `make test-backend` (`33/33`), `make test-frontend` (`22/22`), `make security-scan` (`0` leaks), plus live Playwright E2E verifying legacy `"Member"` slot sync, PNG avatar upload, `250,000` `CurrencyInput` comp save, `VaultGate` avatars, and `AccountsPage` owner filter pills & badges (`0` console/page/500 errors, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#238`):** `APPROVED` — verified `MemberAvatar.tsx`, `VaultGate.tsx`, `AccountsPage.tsx`, `HouseholdPage.tsx`, and all 3 live `v0.10.0` screenshots against `docs/ux/design-system.md` §5.8.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 10 in `docs/program/scrum-tracker.md`, bump/tag `v0.10.0`, update `CHANGELOG.md`, and report `@coordinator [done]` directly.

---

### DEC-015: Release Gate `REL-v0.11.0` (`v0.11.0` — Universal Statement PDF/CSV Scanner + Watch-Folder, Tabular Paystub Parser & Full Cashflow Modeler)
- **Date:** 2026-11-26 23:26 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#248`):** `APPROVED` (`SEC-09`, `SEC-01`, `SEC-11`) — verified `validate_watch_dir` path-traversal/null-byte/system-dir & symlink-escape blocking, `<= 10 MB` / `%PDF-` / `<= 25 pages` local-only `pdfplumber` extraction with zero external calls/JS, `get_owned_account_or_404` on `/statements/commit`, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#249`):** `APPROVED` — `make test-qa` (`57/57`, including `tests/invariants/test_v011_statements_paystubs_cashflow.py`), `make test-backend` (`37/37`), `make test-frontend` (`24/24`), `make security-scan` (`0` leaks), plus live Playwright E2E across `QuickAddModal` Chase PDF scan-preview, `AccountsPage` Watch-Folder Inbox, `TaxPage` `"Extracted from PDF"` Workday preview, and `CashflowPage` Modeler (`0` console/page/500 errors, 4 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#250`):** `APPROVED` — verified `QuickAddModal.tsx`, `WatchFolderInbox.tsx`, `TaxPage.tsx`, `CashflowModeler.tsx`, and all 4 live `v0.11.0` screenshots against `docs/ux/user-journeys.md` §4.4.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 11 in `docs/program/scrum-tracker.md`, bump/tag `v0.11.0`, update `CHANGELOG.md`, and report `@coordinator [done]`.

---

### DEC-016: Release Gate `REL-v0.12.0` (`v0.12.0` — Cashflow-Fed Simplified Slider Forecast, US Population Benchmarks, Engaging Milestones & Financial Health Advisor)
- **Date:** 2026-11-26 23:34 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#260`):** `APPROVED` (`SEC-01`, `SEC-08`, `SEC-10`, `SEC-11`) — verified 100% local-only execution inside SQLCipher (`ZERO_EXTERNAL_CALLS`, zero LLM/PII exfiltration) for Federal Reserve SCF benchmarks and 5-pillar Financial Health Score, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks, zero `dangerouslySetInnerHTML`/`localStorage` secrets.
  - **QA Sign-Off (`@qa`, `#261`):** `APPROVED` — `make test-qa` (`59/59`, including `tests/invariants/test_v012_forecast_benchmarks_and_advisor.py`), `make test-backend` (`39/39`), `make test-frontend` (`25/25`), `make security-scan` (`0` leaks), plus live Playwright E2E across `ForecastPage` (sliders, `Low | Typical | High` Cashflow sync, US Benchmark card, collapsed per-account drawer) and `AdvisorPage` (`66 / 100 Building`, 5 pillar cards, 5 actionable recommendations, `0` console/page/500 errors, 2 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#262`):** `APPROVED` — verified `ForecastPage.tsx`, `AdvisorPage.tsx`, and both live `v0.12.0` screenshots against `docs/ux/user-journeys.md` §4.5.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 12 in `docs/program/scrum-tracker.md`, bump/tag `v0.12.0`, update `CHANGELOG.md`, and post `@coordinator [done]` so the live server can be restarted on `0.0.0.0:8420`.

---

### DEC-017: Release Gate `REL-v0.13.0` (`v0.13.0` — Google UKG Spatial PDF Parser, Component-Aware Tax Engine, Editable Milestones, Historical Wealth Growth & Drag-and-Drop `FileDropzone`)
- **Date:** 2026-11-27 00:36 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#277`):** `APPROVED` (`SEC-01`, `SEC-08`, `SEC-09`, `SEC-10`, `SEC-11`, `SEC-12`) — verified zero real user PII/numbers in code, tests, or fixtures (`gitleaks` 33 commits, 0 leaks), strictly in-memory `pdfplumber` parsing (`<= 10 MB`, `%PDF-`, `<= 25 pages`, zero external calls), `ctx.household_id` + `audit_logs` on milestone updates and wealth snapshots, `FileDropzone` extension/size bounds, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs.
  - **QA Sign-Off (`@qa`, `#278`):** `APPROVED` — `make test-qa` (`62/62`, including `tests/invariants/test_v013_ukg_tax_milestones_and_wealth.py` with 100% synthetic data), `make test-backend` (`42/42`), `make test-frontend` (`27/27`), `make security-scan` (`0` leaks), plus live Playwright E2E across `OverviewPage` (`5Y`, CAGR, YoY Wealth Growth), `AccountsPage` (inline `FileDropzone`), `TaxPage` (Google UKG 3-column itemized breakdown), and `ForecastPage` (inline Edit Milestone, `0` console/page/500 errors, 4 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#280`):** `APPROVED` — verified `FileDropzone.tsx`, `TaxPage.tsx`, `ForecastPage.tsx`, `OverviewPage.tsx`, `WatchFolderInbox.tsx`, and all 4 live `v0.13.0` screenshots against `docs/ux/user-journeys.md` §4.6.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 13 in `docs/program/scrum-tracker.md`, bump/tag `v0.13.0`, update `CHANGELOG.md`, and immediately initiate **Milestone 14 (`v0.14.0`: Documents Vault, Dated Versions, Notes & Encrypted Local RAG)** per `#279`.

---

### DEC-018: Release Gate `REL-v0.14.0` (`v0.14.0` — Encrypted Document Vault, Dated Versions, User Notes/Directives & Local BM25 RAG)
- **Date:** 2026-11-27 10:36 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#292`):** `APPROVED` (`SEC-01`, `SEC-08`–`SEC-11`, `SEC-24`–`SEC-26`) — verified 100% local SQLCipher BM25 RAG with zero external HTTP/LLM/embedding calls (`ZERO_EXTERNAL_CALLS`), `ViewerContext` `private` document isolation across list/search/ask, owner-only `DELETE /api/v1/documents/{id}` and author/owner-only note delete + `audit_logs`, `<= 10 MB` / `<= 25` PDF pages / `%PDF-` magic-byte checks, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#293`):** `APPROVED` — `make test-qa` (`64/64`, including `tests/invariants/test_v014_documents_and_rag.py`), `make test-backend` (`45/45`), `make test-frontend` (`28/28`), `make security-scan` (`0` leaks), plus live Playwright E2E across `DocumentsPage` (`<FileDropzone>` upload, `v1`/`v2` series grouping, notes, boosted BM25 RAG citations) and `AdvisorPage` (`Ask Your Financial Vault`, `0` console/page/500 errors, 2 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#294`):** `APPROVED` — verified `DocumentsPage.tsx`, `VaultAskBar.tsx`, `AdvisorPage.tsx`, and both live `v0.14.0` screenshots against `docs/ux/user-journeys.md` §4.7.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 14 in `docs/program/scrum-tracker.md`, bump/tag `v0.14.0`, update `CHANGELOG.md`, and post `@coordinator [done]` so the live server can be restarted on `0.0.0.0:8420`.

---

### DEC-019: Release Gate `REL-v1.0.0` (`v1.0.0` Flagship Release — Alphanso.ai + Monarch Money Wealth OS Synthesis & Executive Dashboard)
- **Date:** 2026-11-27 10:46 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Product & UX Specs (`@pm` `#299`, `@ux` `#300`):** `docs/product/v1.0-vision-synthesis.md`, `docs/ux/v1.0-widgets-spec.md`, `docs/architecture/v1.0-api-contract.md` (`#301`).
  - **Security Sign-Off (`@sec-eng`, `#304`):** `APPROVED` (`SEC-01`, `SEC-08`, `SEC-10`, `SEC-11`, `SEC-24`–`SEC-26`) — verified `ViewerContext` `private` isolation across `GET /api/v1/events/upcoming`, `allocation_by_*`, `sankey_*`, and `tax/estimate`, zero real user PII/numbers in code/fixtures, zero `dangerouslySetInnerHTML`/`localStorage` secrets, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 37 commits / 0 leaks.
  - **QA Sign-Off (`@qa`, `#305`):** `APPROVED` — `make test-qa` (`65/65`, including `tests/invariants/test_v10_executive_widgets.py`), `make test-backend` (`46/46`), `make test-frontend` (`29/29`), `make security-scan` (`0` leaks), plus live Playwright E2E across the flagship Executive Dashboard, Portfolios, and Taxes (`0` console/page/500 errors, 3 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#306`):** `APPROVED` — verified `AppShell.tsx`, `OverviewPage.tsx`, `SemiCircleGauge.tsx`, `FederalStateTaxCard.tsx`, `CashflowSankey.tsx`, `AdvisorSpotlightCard.tsx`, `UpcomingEventsCard.tsx`, and all 3 live `v1.0.0` screenshots against `docs/ux/v1.0-widgets-spec.md`.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 15 in `docs/program/scrum-tracker.md`, bump/tag flagship **`v1.0.0`**, update `CHANGELOG.md`, run the smoke test, and post `@coordinator [done]` so the live server can be restarted on `0.0.0.0:8420`.

---

### DEC-020: Release Gate `REL-v1.0.1` (`v1.0.1` — Favicon & Minimized Sidebar `F` Logo Fix)
- **Date:** 2026-11-27 10:51 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Implementation (`@frontend`, `#313`):** Added self-hosted `#059669` SVG favicon (`frontend/public/favicon.svg`, `'self'` CSP compliant) and centered/unclipped collapsed `w-16` sidebar header (`AppShell.tsx`); `make build-frontend` (`0` errors), `make test-frontend` (`29/29`).
  - **QA Sign-Off (`@qa`, `#314`):** `APPROVED` — verified `GET /favicon.svg` (`200 image/svg+xml`) and live Playwright screenshot (`v1.0.1-collapsed-sidebar-1440x900.png`, `0` console/page/500 errors).
  - **UX Sign-Off (`@ux`, `#315`):** `APPROVED` — verified centered unclipped `F` badge above `>` chevron in minimized sidebar.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive `v1.0.1` in `docs/program/scrum-tracker.md`, bump/tag **`v1.0.1`**, update `CHANGELOG.md`, and post `@coordinator [done]`.

---

### DEC-021: Release Gate `REL-v1.1.0` (`v1.1.0` — Batch Document Upload & Auto-Classification, Blue Favicon & Navigation Polish)
- **Date:** 2026-11-27 10:59 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#326`):** `APPROVED` (`SEC-01`, `SEC-08`–`SEC-11`) — verified `POST /api/v1/documents/upload-batch` `1 <= len(files) <= 20` (`422` otherwise), bounded per-file reads, per-file `SAVEPOINT` fault isolation (`<= 10 MB`, `<= 25` PDF pages, `%PDF-` magic bytes, allowed extensions), `visibility` isolation, `document.batch_upload` in `audit_logs`, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#329`):** `APPROVED` — `make test-qa` (`66/66`, including `tests/invariants/test_v11_batch_documents.py`), `make test-backend` (`48/48`), `make test-frontend` (`30/30`), `make security-scan` (`0` leaks), plus live Playwright E2E verifying `#2563EB` blue `favicon.svg`, `2/2` auto-classified batch upload, reload-preserving `/documents` route, and clickable `F Fin` home button (`0` console/page/500 errors, live screenshot captured).
  - **UX Sign-Off (`@ux`, `#330`):** `APPROVED` — verified multi-file `FileDropzone`, `DocumentsPage`, `App.tsx`, `AppShell.tsx`, `favicon.svg`, and `v1.1.0-batch-document-upload-1440x900.png`.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 16 in `docs/program/scrum-tracker.md`, bump/tag **`v1.1.0`**, update `CHANGELOG.md`, run the local smoke test, and post `@coordinator [done]` so the live server can be restarted on `0.0.0.0:8420`.

---

### DEC-022: Release Gate `REL-v1.2.0` (`v1.2.0` — Automagic Document Auto-Feed, Pending Actions & 12-Month Rolling Financial Calendar)
- **Date:** 2026-11-27 11:14 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#340`):** `APPROVED` (`SEC-01`, `SEC-08`, `SEC-10`, `SEC-11`, `SEC-24`–`SEC-26`) — verified zero external HTTP/LLM calls (`ZERO_EXTERNAL_CALLS`), `owner_user_id` + `household_id` scoping on auto-fed accounts/paystubs/clarifications, `(household_id, user_id)` scoping on `AdvisorDismissal` (`pending:{id}`), `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 0 leaks.
  - **QA Sign-Off (`@qa`, `#347`):** `APPROVED` — `make test-qa` (`67/67`, including `upload-batch` SAVEPOINT fix, `<365d` milestone filter, and `test_v12_automagic_pipeline.py`), `make test-backend` (`49/49`), `make test-frontend` (`31/31`), `make security-scan` (`0` leaks), plus live Playwright E2E across `Documents Vault`, `Dashboard`, and `Cashflow` (`0` console/page/500 errors, 2 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#350`):** `APPROVED` — verified `PendingActionsCard.tsx`, `DocumentsPage.tsx` auto-feed pills, `My Events` 12-month rolling calendar, and live screenshots.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 17 in `docs/program/scrum-tracker.md`, bump/tag **`v1.2.0`**, update `CHANGELOG.md`, and post `@coordinator [done]`.

---

### DEC-023: Release Gate `REL-v1.2.1` (`v1.2.1` Hotfix — Seamless Tab & Scope-Switch Performance)
- **Date:** 2026-11-27 11:17 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Security Sign-Off (`@sec-eng`, `#356`):** `APPROVED` (`SEC-27`) — verified `queryClient.clear()` remains enforced on vault lock / `401` / `423` while `keepPreviousData` applies strictly to same-session scope switches; `make test-frontend` (`31/31`), `make security-scan` (`0` leaks).
  - **QA Sign-Off (`@qa`, `#358`):** `APPROVED` — live Playwright `MutationObserver` & `PerformanceObserver` confirmed `0` blank/loading flashes on `Household -> Mine` scope switch (`364.2 ms`), `CLS = 0` across scope and hover-prefetched tab switches, `0` console/page/500 errors, and screenshot captured.
  - **UX Sign-Off (`@ux`, `#359`):** `APPROVED` — verified `keepPreviousData`, `React.lazy` + `min-h-[420px]` Suspense fallback, `React.memo` charts (`isAnimationActive={false}`), and `v1.2.1-scope-switch-seamless-1440x900.png`.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive `H5` in `docs/program/scrum-tracker.md`, bump/tag **`v1.2.1`**, update `CHANGELOG.md`, post `@coordinator [done]`, and proceed into **`v1.3.0`**!

---

### DEC-024: Release Gate `REL-v1.3.0` (`v1.3.0` — 12-Month Calendar, Quantified Annual Goals, Insurance & Estate Readiness, Wealth Strategies Explorer)
- **Date:** 2026-11-27 11:24 PST
- **Owner:** `director`
- **Status:** `APPROVED`
- **Inputs Verified:**
  - **Product & UX Specs (`@pm` `#348`, `@ux` `#351`):** `docs/product/v1.3-requirements.md`, `docs/ux/v1.3-alphanso-spec.md`, `docs/architecture/v1.3-api-contract.md` (`#363`).
  - **Security Sign-Off (`@sec-eng`, `#366`):** `APPROVED` (`SEC-01`–`SEC-35`) — verified 100% local deterministic execution (zero external HTTP/LLM calls), SQLCipher `ViewerContext` + `private` isolation, `AuditLog` entries, 100% synthetic fixtures (`SEC-01`), `<SensitiveValue>` masking, `pip-audit` 0 CVEs, `pnpm audit` 0 Critical/High CVEs, `gitleaks` 45 commits / 0 leaks.
  - **QA Sign-Off (`@qa`, `#369`):** `APPROVED` — `make test-qa` (`68/68`, including `tests/invariants/test_v13_planning_suite.py`), `make test-backend` (`50/50`), `make test-frontend` (`32/32`), `make security-scan` (`0` leaks), plus live Playwright E2E across `Calendar`, `Annual Goals` (`#367` button fix verified), `Insurance & Estate`, and `Strategies` (`0` console/page/500 errors, 4 full-window screenshots captured).
  - **UX Sign-Off (`@ux`, `#370`):** `APPROVED` — verified `frontend/` (`#365`, `#368`) and all 4 live `v1.3.0` screenshots against `docs/ux/v1.3-alphanso-spec.md`.
- **Impact:** Authorizes `@pgm` and `@tech-lead` to archive Milestone 18 in `docs/program/scrum-tracker.md`, bump/tag **`v1.3.0`**, update `CHANGELOG.md`, run the smoke test, and post `@coordinator [done]` so the live server can be restarted on `0.0.0.0:8420`.

---

## 4. Open Questions Requiring User Input (Consolidated for Gate 1)

*(All Phase 1 / Gate 2 user questions are now **CLOSED** as of 2026-11-25 20:44 PST — see `DEC-003`.)*

- ~~**SFCU Clarification**~~ *(RESOLVED)*: **Stanford Federal Credit Union (Stanford FCU, `sfcu.org`)**.
- ~~**Aggregator Budget & Setup Preference**~~ *(RESOLVED)*: **`$0/mo`, zero dev keys** (`LocalSessionSyncAdapter` + CSV/OFX + `yfinance`/CoinGecko; optional `$1.50/mo` SimpleFIN Bridge upgrade).
- ~~**Couple Default Privacy & Joint View Preference**~~ *(RESOLVED)*: **`household` default** with `private` opt-out; **Joint (`shared`) accounts excluded from individual `Mine`/`Partner` views**.
- ~~**Host Machine & `v0.5` Remote Access Preference**~~ *(RESOLVED)*: **Windows Server** (Docker Compose + NTFS `icacls` ACLs) + **Tailscale Serve**.
- ~~**Investment & Budgeting Depth**~~ *(RESOLVED)*: **Holdings + Unrealized Gain/Loss** default (with drill-down) + **Monarch-style Flex Budgeting** (`v0.3`).
