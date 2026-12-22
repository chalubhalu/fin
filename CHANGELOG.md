# Changelog

All notable changes to **Fin** are documented in this file.

## [3.18.0] - 2026-12-21

### Added
- **Interactive Multi-Sheet `.xlsx` Preview (`backend/app/services/rag_preview.py`, `frontend/src/components/ui/DocumentPreviewModal.tsx`):**
  - Returned structured `sheets[]` (`name`, `rows[:250]`, `total_rows`, `col_count`) from `GET /api/v1/documents/{id}/preview` using the hardened stdlib `parse_xlsx_sheets` parser.
  - Added interactive spreadsheet grid (`xlsx-preview-table`) with sheet switcher tabs, row/column count badge, live search filter, sticky headers, and right-aligned tabular numeric cells.
- **Expanded File Support & Hardened `.docx` Parser (`backend/app/services/docx_parser.py`, `rag_documents.py`, `DocumentsPage.tsx`):**
  - Added zip-bomb/XXE-hardened stdlib `.docx` parser (`defusedxml`, 10 MB / 50 MB caps, `PK\x03\x04` signature check, `<!DOCTYPE`/`<!ENTITY` rejection) extracting paragraphs and tables.
  - Expanded Vault `ALLOWED_DOC_EXTS` and `FileDropzone` `accept` to 20 formats (`.pdf`, `.txt`, `.md`, `.csv`, `.tsv`, `.xlsx`, `.docx`, `.json`, `.html`, `.htm`, `.ofx`, `.qfx`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.heic`, `.tiff`, `.bmp`).
- **100% Local On-Device OCR (`backend/app/services/ocr_service.py`, `rag_documents.py`, `VaultDocumentCard.tsx`):**
  - Added zero-egress OCR using macOS Apple Vision (`swift` + `VNRecognizeTextRequest` via `CommandLine.arguments[1]`, 15s timeout) with local `tesseract` fallback and automatic scanned-PDF OCR when extracted text is `< 40` chars.
  - Persists `ocr_applied` / `ocr_engine` in `structured_summary_json` and displays quiet `OCR` badges on Vault cards and preview modal.
- **Full Document Metadata Editing (`backend/app/routers/documents.py`, `rag_documents.py`, `DocumentPreviewModal.tsx`):**
  - Extended `PATCH /api/v1/documents/{id}` and added an inline **Edit** panel inside `DocumentPreviewModal` for **Title, Category, Document Date, Visibility (`Household` / `Private`), and Series Key**.
- **Proactive Vault Intelligence Linked to Advisor (`backend/app/services/vault_intelligence.py`, `advisor_chat_service.py`, `DocumentsPage.tsx`, `AdvisorChatPanel.tsx`):**
  - Added `GET /api/v1/documents/insights` detecting missing W-2/paystubs, missing prior-year 1040, stale `>60d` statements, unrouted files, and OCR-ready docs.
  - Added compact **Vault Intelligence** strip with 1-click **`Ask Advisor`** handoff (`useUiStore.pendingAdvisorPrompt`), `Ask Advisor` button in `DocumentPreviewModal`, and a dedicated **`vault_intelligence`** ledger slice inside Advisor context.

## [3.17.1] - 2026-12-21

### Fixed
- **Post-Unlock Load Latency — Eliminated 28-Request Thundering Herd (`frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/App.tsx`):**
  - Removed the eager `useEffect` loop in `OverviewPage.tsx` that fired all 6 non-active `/api/v1/net-worth/history` ranges on mount; range prefetching now runs strictly on `onPointerDown` / `onMouseEnter`.
  - Implemented two-wave prioritized hero loading: **Wave 1** (`T=0ms`, 4 hero queries: `nwSummary`, `nwRealtime`, active `nwSeries`, `accounts`) fires immediately; **Wave 2** (secondary cards: `portfolio`, `cashflow`, `tax`, `advisor`, `events`, `recentTx`) waits until Wave 1 resolves (with a `250ms` fallback so Wave 2 never stalls).
  - Preloaded the `OverviewPage` lazy JS chunk while on `VaultGate` (`!session`) so the bundle is already parsed on unlock.
  - Removed the post-unlock `2s` `prefetchRouteData` storm (`overview`, `tax`, `advisor`, `forecast`) and delayed secondary chunk preloads to `4000ms` idle.

### Added
- **Real E2E Post-Unlock Performance Benchmark (`backend/tests/test_v3171_post_unlock_e2e_perf.py`):**
  - Synthetic SQLCipher lock → unlock → Wave-1 hero benchmark verifying `<500ms` cold / `<100ms` warm SLOs and `Server-Timing` / `X-Response-Time-Ms` headers across all 4 Wave-1 endpoints.

## [3.17.0] - 2026-12-21

### Added
- **RSI First-Principles Financial Correctness & Defense-in-Depth Invariants Engine (`backend/app/services/finance_invariants.py`, `finance_audit_service.py`, `docs/architecture/financial-invariants-rsi.md`):**
  - Created pure, zero-DB-overhead runtime validators (`validate_paystub_sanity`, `validate_tax_estimate_invariants`, `validate_cashflow_summary_invariants`, `validate_forecast_invariants`) with non-blocking structured warning logging (`log_invariant_violations`).
  - Wired runtime invariant checks directly into `tax_service.py`, `cashflow_sankey.py`, `cashflow_plan.py`, and `projection_service.py`.
  - Upgraded `run_first_principles_audit` from **13 → 19** deterministic checks by adding `tax_accounting_identities`, `tax_paystub_sanity` (catching `$80` hours-as-gross traps), `cashflow_accounting_and_scaling`, `cashflow_coverage_integrity`, `forecast_scenario_and_drip_monotonicity`, and `forecast_milestone_w2_shutoff`, plus `total_checks: len(checks)`.
  - Added synthetic metamorphic & property test suite (`backend/tests/test_v3170_finance_invariants_rsi.py`) covering filing statuses (`single`/`mfj`/`non_us`), states (`CA`/`TX`), durations (`1m`/`3m`/`6m`/`12m`), scenarios (`low`/`typical`/`high`), DRIP toggles, and milestone W-2 shutoff/pause transitions.
  - Documented the 4 defense-in-depth layers and standing RSI loop rule in `docs/architecture/financial-invariants-rsi.md`.

## [3.16.3] - 2026-12-21

### Fixed
- **Plan Modeler `Low` / `Typical` / `High` Scenarios (`backend/app/services/projection_service.py`, `frontend/src/features/forecast/ForecastPage.tsx`):**
  - Added a `±15%` savings spread fallback (`0.85×` / `1.15×`) when Cashflow Modeler everyday spending bounds are flat (`cf_low == cf_typical == cf_high and cf_typical > 0`) so all three scenarios always produce distinct savings and net worth curves.
  - Wired `Low` / `Typical` / `High` to also adjust `Annual Growth Rate` (`-2.0%` min `3%`, `10Y Mix` base, `+1.5%` max `14%`) and scale optimistic preview savings for instant 60fps feedback.
- **Visible Effective Growth Rate When DRIP Is Off (`projection_service.py`, `planning.ts`, `ForecastPage.tsx`):**
  - Exposed `effective_compounding_return_bps` inside `assumptions_summary` and updated the `Annual Growth Rate` readout (`effective-growth-rate-value`) to subtract weighted dividend yield immediately when DRIP is turned off, with an inline `(excl. X.XX% div · DRIP off)` label.

## [3.16.2] - 2026-12-21

### Added
- **Plaid 24-Month Transaction History Request (`backend/app/services/plaid_config.py`):**
  - Added `transactions: {"days_requested": 730}` to `/link/token/create` whenever `transactions` is requested so newly linked or re-linked institutions pull up to 24 months of history (with clean retry fallback if rejected with `invalid_field` / `not supported`).

### Fixed
- **Stricter Partial Leading Boundary-Month Filtering (`backend/app/services/analytics/cashflow_sankey.py`):**
  - Updated `_compute_expense_coverage_bounds()` to inspect each month's earliest posted date (`func.min(Transaction.posted_date)`) and trim partial leading boundary months whose spend is `< 35%` of median or starts after the 7th with `< 65%` of median (preventing partial late-August slices from polluting Cashflow).

## [3.16.1] - 2026-12-21

### Added
- **Data-Aware Cashflow Coverage Bounds (`backend/app/services/analytics/cashflow_sankey.py`, `frontend/src/components/ui/DatePicker.tsx`, `OverviewPage.tsx`, `CashflowPage.tsx`):**
  - Added `_compute_expense_coverage_bounds()` returning `data_coverage` (`earliest_valid_month`, `latest_valid_month`, `available_months_through_selected`) from scoped outflow transactions, filtering out stray low-volume/low-spend pre-sync months (`tx_count >= 3` or spend `>= max($100, 20% of median)`).
  - Added `minMonth`/`maxMonth` bounds on `MonthPicker` (disabling out-of-range months and year chevrons), auto-clamped selected months, gated `3m`/`6m`/`1y`/`Quarterly`/`Annual` durations when coverage is insufficient (with automatic step-down), and added a subtle `Expense history starts ...` note inside Overview's `Options` drawer.
- **Advisor Tax-Advantaged Maximization & IRS Statutory Limits (`backend/app/services/tax_service.py`, `advisor_chat_service.py`):**
  - Exposed `pretax_401k_minor`, `pretax_hsa_minor`, `hsa_er_seed_minor`, and `tax_advantaged_utilization` (per-partner 401(k) EE, 415(c) total including ER match & Mega Backdoor after-tax, plus Household HSA including 55+ catch-up and `MAXED` / remaining status) on `GET /api/v1/tax/estimate`.
  - Added a dedicated `tax_advantaged` ledger slice directly after `tax` across all Advisor focus presets so Gemma can directly verify whether 401(k), Mega Backdoor, and HSA contributions are maximized.

### Fixed
- **Hidden Citation Punctuation Artifact (`frontend/src/features/advisor/AdvisorMarkdown.tsx`):**
  - Updated `stripCitationTags` to collapse `,\s*\.` / `;\s*\.` → `.` so stripping hidden inline citations never leaves `balance,.` or `withholding;.`.

## [3.16.0] - 2026-12-21

### Fixed
- **Cashflow W-2/YTD Income Reconciliation & Monthly Consistency (`backend/app/services/analytics/cashflow_sankey.py`, `cashflow_plan.py`):**
  - Added `_compute_ytd_monthly_income_breakdown()` using the same `latest_by_partner` rule as Taxes so `source="auto"` derives steady, duration-scaled monthly `Salary & Payroll`, `RSU / Equity Vesting` (net of proportional effective tax), and `Payroll Retirement & HSA` from uploaded W-2/YTD paystubs instead of erratic bank deposits or lumpy RSU vests (while preserving actual bank expenses & non-payroll dividend/other income).
  - Fingerprinted `PaystubSnapshot` in `_cashflow_state_stamp` so uploading/updating paystubs immediately invalidates `_CASHFLOW_SUMMARY_CACHE`.
  - Fixed `_build_plan_cashflow_summary` to accept `months` (`span`) and scale all plan flows strictly `1×`/`3×`/`6×`/`12×`, returning `income_source` (`ytd_paystubs` | `transactions` | `plan`) and `period_months`.
- **Cashflow Duration Scaling & KPI Math (`frontend/src/features/cashflow/CashflowPage.tsx`, `OverviewPage.tsx`):**
  - Removed future-month `-12` / quarter-end snapping in `CashflowPage.tsx` so `Monthly` (`1m`), `Quarterly` (`3m`), and `Annual` (`12m`) always trail the selected `month`.
  - Fixed Overview Cash Flow KPI card to display `cf.income_minor` and `Math.abs(cf.expense_minor)` so `Income − Expenses === Net` always holds across every timeframe.
- **Zero Layout Shift on Taxes `Federal` ↔ `State` Toggle (`frontend/src/components/widgets/FederalStateTaxCard.tsx`):**
  - Moved the dynamic state code (`State (CA)`) directly inside the `SegmentedControl` option label and removed the conditional row below it so toggling tabs never shifts vertical layout.

### Improved
- **Upfront Overview Cash Flow Time Controls (`frontend/src/features/overview/OverviewPage.tsx`):**
  - Placed `MonthPicker` and `Duration` `<Select>` directly beneath the Cash Flow card header (always accessible without opening `Options`), folded `Include transfers` and `Open Modeler →` into the collapsed `Options` drawer, and kept the `Details` expand button in the header.
  - Added subtle `W-2 / YTD` provenance badges on Overview and Cashflow KPIs when income is derived from uploaded paystubs.

## [3.15.3] - 2026-12-21

### Added
- **Milestone-Aware W-2 Income Shutoff Intelligence (`backend/app/services/projection_service.py`, `frontend/src/types/schemas/planning.ts`, `ForecastPage.tsx`):**
  - Household **Retirement** milestones automatically stop W-2 income and savings contributions after `target_year` and draw down inflation-adjusted modeled living expenses from savings.
  - Partner-specific **Retirement** milestones in multi-member households scale W-2 income proportionally until all members retire.
  - **Sabbatical** milestones pause W-2 contributions for `target_year` only and resume the following year.
  - Forecast points now report `w2_income_active`, `w2_income_factor_bps`, and `annual_contribution_minor`; milestones return explicit `modeling_effect` descriptions rendered as subtle pills on milestone cards and reflected in slider previews & chart tooltips.
  - Upgraded `_projection_state_stamp` to fingerprint milestone mutations so `_FORECAST_CACHE` invalidates immediately.

### Improved
- **Simplified Plan Milestones Creation (`frontend/src/features/forecast/AddMilestoneModal.tsx`, `ForecastPage.tsx`):**
  - Replaced the always-open 6-field milestone form with a calm `+ Add` button (plus empty-state quick preset chips) opening a mobile-first bottom sheet / desktop dialog.
  - Added one-tap presets (`Retirement`, `Home Purchase`, `College 529`, `Sabbatical`, `Custom`), smart-modeling callouts for Retirement/Sabbatical, 3 default core fields (`Title`, `Target Year` + `+3y/+5y/+10y/+20y` chips, `Target Amount`), and tucked `Person` & `One-Time Impact` behind a collapsed `More options` toggle.

## [3.15.2] - 2026-12-21

### Improved
- **Advisor UI Polish (`frontend/src/features/advisor/AdvisorMarkdown.tsx`, `AdvisorChatPanel.tsx`):**
  - Hidden model name (`model_used`) and inline citation badges (`[1]`) by default so responses read cleanly; both reveal only when expanding `Sources (N)`.
  - Removed the `Regenerate` button from assistant message actions for a calmer hairline action row (`Copy` + `Sources (N)`).
  - Separated a clearly labeled **`Next steps`** section below a hairline divider, capping combined actions and follow-ups to at most 3 items (up to 1 top action + up to 2 follow-ups, or up to 3 follow-ups).
  - Suppressed the sharp global `*:focus-visible` rectangle on the composer `<textarea>` and highlighted the outer `rounded-2xl` composer pill smoothly via `focus-within:ring-2`.

## [3.15.1] - 2026-12-21

### Fixed
- **Orphaned Duplicate Holding Rows on `Holdings` ↔ `Asset Type` Toggle (`frontend/src/components/charts/SemiCircleGauge.tsx`):**
  - Aggregated positive holdings by normalized ticker symbol (`holding:${sym}`) and trimmed name fallback (`holding-name:${idx}`) in `buildHoldingsGaugeBuckets()` so positions held across multiple accounts combine cleanly into a single row with unique keys.
  - Switched SVG arc and legend row React keys in `SemiCircleGaugeImpl` to composite unique keys (`${key}-${idx}`) so toggling `Holdings` ↔ `Asset Type` can never orphan stale DOM nodes.
  - Added regression tests (`frontend/src/components/charts/__tests__/SemiCircleGauge.test.tsx`).

## [3.15.0] - 2026-12-21

### Added
- **Reimagined Document Vault Preview Gallery (`frontend/src/features/documents/DocumentsPage.tsx`, `VaultDocumentCard.tsx`):**
  - Removed `Ask Vault` (`VaultAskBar`) from the Vault page for a calmer, file-first experience.
  - Replaced the 8-input upload form with a zero-input dropzone/button that auto-uploads on drop/select; optional overrides (`Title`, `Category`, `Document Date`, `Series Key`, `Visibility`) are tucked behind a collapsed `Options` toggle.
  - Switched documents to a responsive preview gallery (`1`/`2`/`3` columns) with clickable inline PDF (`<iframe>` over `/api/v1/documents/{id}/content`), image, and structured paper-sheet thumbnails opening `DocumentPreviewModal`.
  - Collapsed document notes behind a quiet `+ Note` / `Notes (N)` toggle with a single-line input and Enter/Save (defaulting to `general`).
- **Taxes Income & YTD Summary Breakdown (`backend/app/services/tax_service.py`, `frontend/src/features/tax/TaxPage.tsx`, `frontend/src/types/schemas/tax.ts`):**
  - Added `income_breakdown` to `GET /api/v1/tax/estimate` listing `included_paystubs` (latest per partner with `annualization_mode`, `ytd_gross_minor`, `counted_gross_minor`, and withholdings), `superseded_paystubs` (`reason: "superseded_by_newer"`, `superseded_by_id`), `other_income_minor`, deduction summary, and `selection_rule`.
  - Added the **Income & YTD Sources Used** card and `Included` / `Superseded` / `{tax_year}` status badges in the **Ingested Paystubs** list so multiple uploaded YTD summaries are reconciled transparently without double-counting.
- **Accessible Interactive `InfoTooltip` (`frontend/src/components/ui/InfoTooltip.tsx`):**
  - Added a click/tap-friendly button + `role="tooltip"` popover supporting keyboard `Escape`, outside-tap dismiss, hover/focus, and left/right edge alignment.

### Fixed
- **Taxes Info Icons Not Working (`frontend/src/components/widgets/FederalStateTaxCard.tsx`):**
  - Replaced non-interactive `<span title={...}>` tooltips (which do not open on mobile tap or desktop click) with interactive `<InfoTooltip />` buttons.

## [3.14.2] - 2026-12-21

### Fixed
- **Overview Customize Button Hidden by Default (`frontend/src/features/overview/OverviewPage.tsx`):**
  - Replaced leftover local `useState(false)` with `useUiStore.dashboardCustomizeMode` / `setDashboardCustomizeMode` and wrapped the entire top customize toolbar (`Reset Layout` + `Done Customizing`) in `{customizeMode && (...)}` so no Customize button or empty toolbar row renders on Home unless launched from **More** (mobile) or the desktop sidebar footer.

## [3.14.1] - 2026-12-21

### Fixed
- **Paystub PDF Parser — Hours-as-Gross & Workday/UltiPro 4-Column Support (`backend/app/services/pdf_parser.py`):**
  - Tightened `_MONEY_RE` with negative lookahead `(?!\d)`, stripped 4–6 decimal hour floats prior to money extraction, and skipped `"hour"` rows in Earnings so `Total Hours` (`64.000000` / `80.000000`) can never overwrite `ytd_gross_minor` with `$80`.
  - Added authoritative `Pay Summary` → `YTD` → `Gross` extraction and guarded `_detect_table_section` from misclassifying `Pay Summary` tables.
  - Added 4-column Deductions (`Employee Current | Employee YTD | Employer Current | Employer YTD`) support preserving 2-column UKG layouts, recognized `401k er match` / `er match` / `employer match`, expanded Earnings/Tax categorization (`holiday`, `personal time`, `pto`, `tip`, `ca disability` / `disability employee`), and widened `_parse_ukg_text_fallback`.
  - Added 100% synthetic regression test suite (`backend/tests/test_v3141_paystub_parser.py`).

## [3.14.0] - 2026-12-21

### Added
- **Default `VOO` Benchmark Proxy for Unknown Portfolios (`Account.proxy_symbol`, Alembic `0005_v3140_account_proxy_symbol.py`):**
  - Unknown investment & retirement accounts without individual holdings now default to **`VOO`** (`pricing_mode: "proxy_benchmark"`, applying cached `SecurityQuote` day-change %, excluded from `untracked_accounts`).
  - Added **Fallback Benchmark Proxy** `<Select>` (`VOO`, `VTI`, `VXUS`, `BND`, `CONSTANT`) in `EditAccountModal` and respected `proxy_symbol` in `compute_10y_weighted_return()`.

### Improved
- **Instant Default Overview Load (`net_worth.py`, `OverviewPage.tsx`, `App.tsx`):**
  - Cached `compute_net_worth_history` in `read_cache.py` (`30s` write-invalidated TTL; warm `p50=1.91ms / p95=12.64ms`).
  - Removed eager 6-range `useEffect` burst on Overview mount (ranges prefetch on `onPointerDown` / `onMouseEnter`) and delayed idle background route warmup to `2000ms`.
- **Compact Collapsible `ScopeSwitcher` (`ScopeSwitcher.tsx`):**
  - Collapsed to show only the selected scope pill (`● Household ▾`) by default, opening a clean dropdown on click.
- **Dashboard `Customize` Moved to `More` / Sidebar (`ui-store.ts`, `AppShell.tsx`, `OverviewPage.tsx`):**
  - Removed default-visible `Customize` button and constant-value warning from Overview; added `Customize Dashboard` inside mobile `More` and desktop sidebar footer.
- **Muse-Style Monothread Advisor & Flush Composer (`AdvisorChatPanel.tsx`):**
  - Auto-resumes latest thread by default (`hasAutoResumedRef`), removed useless `Focus` selector, simplified composer to a single horizontal pill anchored flush above the mobile bottom tab bar.
- **Simpler, Dynamic Taxes View (`TaxPage.tsx`):**
  - Removed hardcoded `CA` / `MFJ` text, rendered dynamic `state_code` / `state_name` & `filing_status_label`, led with `Estimated {taxYear} Tax Position`, and wired `onNavigate` into `<IncomeReconciliationBanner />` so every warning always has an actionable CTA.
- **Single-Line Holdings Allocation (`SemiCircleGauge.tsx`):**
  - Formatted Holdings labels as clean ticker symbols without repetition and enforced single-line `truncate` + `shrink-0 whitespace-nowrap` rows.

### Fixed
- **Plan Modeler `7.00%` vs `10Y Mix` Alignment (`projection_service.py`):** Removed `len(saved) == 0` guard so legacy default `700` bps always auto-adopts bounded `10Y Mix` unless explicitly overridden or customized.
- **False-Positive `missing_tax_w2` & Phantom `$0` Tax Return (`income_reconciliation.py`, `tax_service.py`):** Compares uploaded YTD paystubs against `expected_partner_count` (not split Cashflow streams) and filters all-`$0` non-return PDF packets from `filed_return`.
- **Mobile Viewport-Clamped `DatePicker` / `MonthPicker` (`DatePicker.tsx`):** Centered modal sheet with `datepicker-backdrop` on `< sm` so calendar columns (`Fr`, `Sa`) never clip off-screen.

## [3.13.0] - 2026-12-21

### Added
- **CUJ Latency SLOs & Read-Cache Telemetry (`docs/architecture/performance-slos.md`, `backend/app/services/read_cache.py`, `backend/app/main.py`, `backend/tests/test_v3130_performance_slos.py`):**
  - Defined p50/p95 SLO gates across CUJ-01..CUJ-09 (`health`/`auth` `<15ms`, warm tab switches `<40ms`, cold Monte Carlo `<150ms`, Advisor first SSE event `<150ms`).
  - Added thread-safe `30s` TTL write-invalidated read cache across Net Worth, Portfolio, Cashflow, Tax, Advisor, Forecast, and Monte Carlo (auto-invalidated on mutations and SQLAlchemy flushes/commits, skipping read-only `/projections/simulate`).
  - Added `Server-Timing` and `X-Response-Time-Ms` response headers, bypassed GZip on all `/stream` SSE paths, increased SQLCipher `PRAGMA cache_size` to `-32000` (32 MB), and broke a recursive `_default_effective_tax_bps → compute_tax_estimate → reconcile_income_sources` loop (cold Monte Carlo `195ms → 47.82ms`).
- **Dividend Reinvestment (DRIP) & Realized Historical CAGR (`backend/app/services/projection_service.py`, `backend/app/routers/projections.py`):**
  - Split `HISTORICAL_10Y_BENCHMARKS` into `price_return_10y_bps` + `dividend_yield_bps` = `return_10y_bps` and exposed `weighted_price_return_bps`, `weighted_dividend_yield_bps`, and realized `historical_cagr_bps`.
  - Added `reinvest_dividends: bool = True` across `simulate_forecast()`, `GET /api/v1/projections/forecast`, and `POST /api/v1/projections/simulate`, returning `projected_reinvested_dividends_minor` and `annual_dividend_income_minor`.
- **Allocation `Asset Type | Holdings` Toggle (`SemiCircleGauge.tsx`, `OverviewPage.tsx`, `PortfolioPage.tsx`):**
  - Added `allocation-lens-toggle` switching seamlessly between asset classes and top 7 holdings (+ `Other Holdings`) inside the zero-cutoff gauge.

### Improved
- **Zero-Wait Prefetch & 60fps Plan Modeling (`App.tsx`, `AppShell.tsx`, `ForecastPage.tsx`, `TaxPage.tsx`, `PortfolioPage.tsx`):**
  - Added idle chunk + React Query prefetch for primary tabs post-unlock, `onPointerDown` prefetch on mobile bottom nav, and `placeholderData: keepPreviousData` across primary tab queries.
  - Added instant client-side `useMemo` compound curve preview while dragging Plan sliders or toggling DRIP, auto-aligned untouched legacy `700` bps `ProjectionSettings` rows to the bounded `10Y Mix`, and expanded `_normalize_10y_asset_bucket()` for equity funds/RSUs/401(k)/IRA/Roth/brokerage labels.
- **Pruned, Mobile-First Overview & Chart Surfaces:**
  - Removed YoY Growth block from Overview Net Worth details (`OverviewNetWorthDetails.tsx`).
  - Pruned `Nominal` view switcher and all chart `Table` view toggles across `ForecastPage.tsx`, `NetWorthChart.tsx`, `AllocationChart.tsx`, `CashflowSankey.tsx`, and `SemiCircleGauge.tsx`; removed redundant scope pill and `Live 60s` noise from Overview Net Worth hero.
  - Replaced Overview's `"Show Flow Diagram"` button & embedded Sankey with a default mobile-friendly Cash Flow chart (`overview-cashflow-chart`: single-line `Income | Expenses | Net` KPI strip, comparison bars, Top 5 outflow category bars, and `Include transfers` tucked under `Options`).

## [3.12.0] - 2026-12-21

### Added
- **10-Year Asset-Weighted Return Modeling (`backend/app/services/projection_service.py`):**
  - Added cited `2016–2025` trailing 10-year annualized total-return ETF benchmarks (`HISTORICAL_10Y_BENCHMARKS`: `VTI`, `VXUS`, `BND`, `SGOV`, `VNQ`, conservative `BTC` cap, `AOR`) and `compute_10y_weighted_return(db, ctx, scope)` weighting exact live holdings and non-investment asset balances (with balanced `60/40` fallback on empty vaults).
  - Exposed `historical_10y_model` in both `get_assumptions_payload()` and `simulate_forecast()`, and defaulted `ProjectionSettings.unified_return_bps` from the user's 10Y weighted asset mix when no custom setting is saved yet.
- **Structural Cashflow ↔ Tax Income Reconciliation (`backend/app/services/income_reconciliation.py`, `IncomeReconciliationBanner.tsx`):**
  - Added a single shared read-only reconciliation check comparing Cashflow Model active income streams & annualized gross against Tax Engine paystub/W-2/filed-return sources (`missing_tax_w2`, `missing_cashflow_stream`, `rsu_gap`, `amount_drift`, `reconciled`, `no_data`).
  - Wired into `compute_tax_estimate()`, `get_cashflow_model()`, `advisor_chat_service.py`, `TaxPage.tsx`, and `CashflowModeler.tsx` — surfacing a calm banner with a 1-click resolution CTA only when sources diverge.
- **UI/UX Critique & Standing Product Principles (`docs/ux/ui-critique-robinhood-monarch.md`):**
  - Codified 7 standing Fin product/UX principles benchmarked against Robinhood, Monarch Money, and Antigravity / Gemini / Muse.

### Improved
- **Allocation by Asset Type (`SemiCircleGauge.tsx`, `OverviewPage.tsx`, `PortfolioPage.tsx`):**
  - Removed the unhelpful **Allocation by Account type** gauge from both Overview and Portfolio.
  - Redesigned **Allocation by Asset type** with a spacious `max-w-[200px]` arc readout and full-width single-column non-truncated breakdown rows with proportional fill bars.
- **Wealthfront/Monarch-Style Plan Default (`ForecastPage.tsx`):**
  - Inverted the Plan view so the Projected Net Worth hero figure, `Real | Nominal` toggle, and projection chart appear **above the fold**.
  - Moved sliders, per-account overrides, the **10-Year Historical Return Breakdown** (with 1-click `"Use 10Y Mix"` button), and benchmarks below inside a collapsed **`Assumptions & Modeling`** section (unified mobile & desktop parity).
- **Minimal Antigravity / Gemini / Muse Advisor Source Footer (`AdvisorChatPanel.tsx`):**
  - Replaced the multi-row wrapping citation pill wall with a quiet single-line expandable **`Sources (N)`** toggle inline beside `Copy · Regenerate` (inline `[1]`, `[2]` pills inside prose remain directly clickable).

## [3.11.1] - 2026-12-21

### Fixed
- **Advisor Live Vault Grounding (`backend/app/services/advisor_chat_service.py`):**
  - Fixed the silent `TypeError` crash calling `compute_tax_estimate(db, ctx, scope, tax_year=tax_year)` (swapped arguments) — now called cleanly with keyword args `(db, ctx, tax_year=tax_year, scope=scope)`.
  - Fixed mismatched dict keys that silently returned `$0` / empty text: Tax Estimate (`annualized_gross_minor`, `total_liability_minor`, `projected_total_withheld_minor`, `safe_harbor_target_minor`, `safe_harbor_gap_minor`, `federal.effective_rate_bps`, `state.effective_rate_bps`, etc.), Net Worth (`assets_minor` / `liabilities_minor`, preferring live repriced `compute_realtime_net_worth`), and 4-Pillar Insights (`rationale`).
  - Wired **all** integrated Fin pillars into every Advisor turn (Net Worth & Accounts, Portfolio Holdings, Cashflow Actuals, Cashflow Model, Tax Estimate, Retirement Forecast, 4-Pillar Insights, and Vault Docs), ordered with the active `context_preset` as Source `[1]`.
  - Deduplicated Vault document citations by `document_id` (merging up to 3 unique `section_label`s per document across up to 4 distinct docs) so duplicate chunks from the same PDF no longer crowd source pills.
  - Matched `suggested_actions` checklist tasks to the active pillar (e.g., Tax questions pick a tax recommendation instead of a portfolio concentration alert).
  - Replaced silent `except Exception: pass` blocks in context assembly with `logger.warning(..., exc_info=True)`.
- **Mobile Advisor Composer Clearance (`frontend/src/features/advisor/AdvisorChatPanel.tsx`):**
  - Floated the sticky composer above the fixed mobile bottom tab bar (`sticky bottom-[calc(4rem+env(safe-area-inset-bottom))] md:bottom-0 z-10`) with solid `--bg-canvas` backing and proper scroll padding so the Focus selector and Send button are never clipped.

## [3.11.0] - 2026-12-21

### Improved
- **Robinhood × Monarch Calm Low-Chrome Redesign (Unified Mobile-First + Desktop Parity):**
  - **Flat Low-Drama Design Tokens (`frontend/src/index.css`):** Softened canvas/surface contrast (`--bg-canvas: #F6F7F9` / `#0B0E14`, `--border-subtle: #EAECEF` / `#1E2433`) and removed heavy card shadows (`--shadow-card: none`).
  - **Single-Row Header & De-Crowded Mobile Chrome (`frontend/src/components/layout/AppShell.tsx`):** Removed the separate 48px mobile Scope Switcher bar (inline compact `ScopeSwitcher` in header instead), trimmed mobile header actions to 2 borderless ghost icons (`Search` + `NotificationBell`), moved `Privacy`, `Add Account`, `Theme`, and `Lock Vault` into a Quick Actions grid inside `More`, and added subtle `backdrop-blur-md` frosting on the 5-slot bottom bar (**Overview · Taxes · Advisor · Plan · More**).
  - **Pure Net Worth Hero (`frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/components/charts/NetWorthChart.tsx`):** Enlarged hero balance (`text-[36px] sm:text-[42px]`), replaced 3 stacked colored pills with 1 inline delta line + tiny muted `Today · CAGR` caption, added `minimal` continuous curve mode (zero gridlines/Y-axis clutter/helper caption on hero), switched timeframe selector to pill-free underline tabs, and collapsed chart `Options` by default on both mobile and desktop (with `Table view` inside `Options`).
  - **Glanceable Cash Flow Snapshot (`frontend/src/features/overview/OverviewPage.tsx`):** Added a crisp proportional Income / Expenses / Net saved flow bar with an expandable `"Show Flow Diagram"` toggle (`overview-sankey-toggle`, collapsed by default on both mobile and desktop) so Home stays calm and scannable.

## [3.10.0] - 2026-12-21

### Added
- **True SSE Streaming Local Advisor (`POST /api/v1/advisor/threads/{thread_id}/messages/stream`):**
  - Streams live tokens from local Ollama (`/api/chat`, `keep_alive: "10m"`, `num_predict: 900`, `temperature: 0.25`) or OpenAI-compat servers (`stream: true`), with optimistic user message echo, blinking cursor, **Stop** abort button (`AbortController`), and graceful deterministic fallback.
- **Unified Numbered Inline Citations (`[1]`, `[2]`):**
  - Combines live SQLCipher ledger slices (`Net Worth & Accounts`, `Portfolio Holdings`, `Cashflow`, `Taxes`) and BM25 Vault document matches in a single 1-based numbered source list.
  - Renders clickable inline superscript pills inside safe React text nodes (`AdvisorMarkdown.tsx`, zero `rehype-raw` / `dangerouslySetInnerHTML`) with preview popovers (`AdvisorCitations.tsx`) that link directly to documents (`DocumentPreviewModal`) or workspaces (`onNavigate`), plus a compact source strip beneath each reply.
- **Conversation Edit & Rewind (`edit_from_message_id`):**
  - Hover/tap **Edit** on any user message to rewind from that turn forward and continue the conversation cleanly (enforces strict thread ownership and `404` safety).

### Improved
- **Zero-Slop Minimal Advisor UI (`AdvisorPage.tsx`, `AdvisorChatPanel.tsx`):**
  - Removed verbose hero banner, nested 3-pane cockpit borders, repeated 4-badge KPI strips, and boilerplate filler prompts.
  - Unified mobile and desktop around one calm single-column reading canvas (`max-w-[760px] mx-auto`), collapsible `History` and `Tasks` slide-over drawers, minimal composer pill (inline Focus select, model status dot, circular Send/Stop), contextual `FOLLOWUPS:` parsing/stripping, compact 8-turn memory, and max 2 relevant suggested actions.
- **Mobile-First, Unified Desktop Parity (`AppShell.tsx`, `CashflowSankey.tsx`, `LedgerNetworkView.tsx`):**
  - Reordered desktop `PRIMARY_WORKSPACES` to match mobile priority order (**Overview**, **Taxes**, **Advisor**, **Plan**, **Accounts**, **Portfolio**, **Cashflow**, **Vault**, **Checklist**).
  - Exposed `Flow List | Chart | Table` on **both** mobile (default `Flow List`) and desktop (default `Chart`) in `CashflowSankey.tsx`, and `Cards | Network` on **both** mobile (default `Cards`) and desktop (default `Network`) in `LedgerNetworkView.tsx`.

## [3.9.4] - 2026-12-21

### Improved
- **Mobile Bottom Navigation Reorder (`frontend/src/components/layout/AppShell.tsx`):**
  - Reordered the 5-slot mobile bottom bar to **Overview**, **Taxes**, **Advisor** (centered in slot 3 of 5 with a subtle brand pill accent), **Plan**, and **More**.
  - Dynamically populated the **More** sheet with **Accounts**, **Portfolio**, **Cashflow**, **Vault**, **Checklist**, **Household**, and **Settings** so no workspace is duplicated or lost while desktop sidebar ordering remains unchanged.
- **Mobile-First Cashflow Sankey & Dense Charts (`CashflowSankey.tsx`, `SankeyInspectors.tsx`, `LedgerNetworkView.tsx`, `NetWorthChart.tsx`):**
  - Added a touch-friendly **Flow List** view (`sankey-mobile-flow`) as the default on `< 640px` screens with proportional flow bars, drill-down chevrons, `← Back` / breadcrumb `Reset`, tap-to-inspect details, and a `Flow List | Chart | Table` switcher with a horizontal swipe hint when viewing the SVG chart.
  - Added stacked mobile transaction inspector cards (`sm:hidden`) inside `SankeyTransactionInspector`.
  - Added a mobile card list (`ledger-network-mobile-list`) with tap-to-inspect reconciliation details in `LedgerNetworkView.tsx`.
  - Tightened `NetWorthChart.tsx` for narrow screens (`minTickGap={40}`, compact `width={52}` `YAxis`, viewport-clamped Tooltip, `min-h-[36px] sm:min-h-0` Table toggle).
- **Mobile Advisor Tabs & Responsive Controls (`AdvisorChatPanel.tsx`, `SegmentedControl.tsx`, `CashflowPage.tsx`, `CashflowModeler.tsx`, `AccountModals.tsx`, `PortfolioAccountView.tsx`):**
  - Added a mobile-only `Chat | History | Tasks` tab switcher (`advisor-mobile-tabs`, defaulting to `Chat`) so starter prompts, messages, and the composer appear immediately above the fold on mobile, with `text-base sm:text-xs` input (preventing iOS auto-zoom) and `min-h-[44px]` Send button.
  - Updated `SegmentedControl.tsx` to scroll cleanly in a single swipeable row on mobile (`flex-nowrap overflow-x-auto sm:flex-wrap`).
  - Made narrow 3-column form/summary grids stack responsively (`grid-cols-1 sm:grid-cols-3` / `grid-cols-2 sm:grid-cols-3`).

### Fixed
- **Cashflow Sankey Label Clipping & Overflow Hardening (`CashflowSankey.tsx`, `SankeyInspectors.tsx`):**
  - Rendered active/hovered node label pills in a final top-layer SVG overlay (`sankey-active-label-layer`) so they never sit underneath adjacent bars or ribbons.
  - Formatted SVG node amounts with `formatMinorCompact` in narrow lanes (`< 116px`) to prevent text bleeding into adjacent columns.
  - Wrapped the Sankey `Table` view in `overflow-x-auto` to prevent horizontal overflow on mobile.
  - Made `sankey-hidden-labels-hint` clickable to jump straight to all items on touch devices without hover.
  - Replaced misleading `"of income"` wording with `"of total flow"` when inflows include `"From Existing Savings"`.

## [3.9.3] - 2026-12-21

### Fixed
- **Mobile Notifications Center (`frontend/src/components/layout/NotificationBell.tsx`):**
  - Switched the Notifications popover on mobile (`< sm`) from an anchored right-aligned box that clipped off the left edge to a viewport-clamped scrollable sheet (`fixed inset-x-3 top-[4.25rem] max-h-[calc(100dvh-6rem)]`) with a tap-to-close backdrop (`notifications-backdrop`), comfortable tap targets, and `min-w-0 break-words` text wrapping.
  - Kept the anchored `380px` dropdown on desktop (`sm:absolute sm:right-0 sm:w-[380px]`).
  - Verified on live browser viewports (`1280×800`, `390×844`, and `360×800`) and expanded `NotificationBell.test.tsx`.

## [3.9.2] - 2026-12-21

### Improved
- **Auto-Launch Biometrics on Unlock (`frontend/src/features/vault/VaultGate.tsx`):**
  - Automatically opens the OS Face ID / Touch ID / Biometrics prompt once per selected member when biometrics are enrolled and supported, with zero button tap required.
  - Silently falls back to the unlock button + passphrase form (without a red error alert) if the browser blocks auto-prompting without a user gesture or the user cancels (`NotAllowedError`, `AbortError`, `SecurityError`, or `DOMException`).
  - Added auto-unlock and silent-fallback retry tests in `frontend/src/features/vault/__tests__/Biometrics.test.tsx`.

## [3.9.1] - 2026-12-21

### Fixed
- **Forecast Starting Net Worth Alignment (`backend/app/services/projection_service.py`):**
  - Aligned `simulate_forecast()` (`starting_net_worth_minor`) and `get_assumptions_payload()` per-account balances with Overview's live repriced `compute_realtime_net_worth()` (incorporating live market-quote holdings repricing and 0-balance crash guardrails, zero variance).
  - Updated `_projection_state_stamp()` to include holdings/quotes so `_FORECAST_CACHE` invalidates automatically on quote refreshes.
  - Added regression assertions in `backend/tests/test_v221_realtime_nw_and_goals.py`.

## [3.9.0] - 2026-12-21

### Added
- **Mobile Biometrics Login (WebAuthn / Passkeys — Face ID, Touch ID, Android Fingerprint):**
  - Added Duo Labs `webauthn` backend verification (`backend/app/services/webauthn_service.py`, `backend/app/routers/auth.py`) with `type: "passkey"` SQLCipher key envelope slots (`HKDF` hardware PRF mode + `HttpOnly`/`SameSite=Strict`/`Secure` `fin_bio_wrap` device-bound fallback cookie — zero plaintext secrets/DEK/KEK stored in `vault.key.json`), single-use 120s challenges, `require_user_verification=True`, monotonic `sign_count`, rate limiting, and `AuditLog` tracking.
  - Added `has_passkeys` on `GET /api/v1/vault/users`, `BiometricsCard.tsx` in **Settings → Vault & Session Security** (enroll/list/revoke + HTTPS/Tailscale guidance), and a thumb-friendly (`min-h-[48px]`) **"Unlock with Face ID / Biometrics"** button in `VaultGate.tsx`.
- **Dedicated Agentic Advisor Workspace (Gemma 4 Multi-Turn Chat & Threads):**
  - Promoted **Advisor** to a primary side-nav workspace with persistent SQLCipher `AdvisorThread` / `AdvisorMessage` history, starter prompts, GFM Markdown tables (`react-markdown` + `remark-gfm`, zero `rehype-raw`), KPI metric strip, transparent grounding trace, 1-click `+ Add to Checklist` actions, Regenerate, and a collapsible right-hand Tasks & Insights rail.
- **Top-Bar Notifications Center (Bell Icon with Smart Capping & Recurrence):**
  - Added `NotificationState` persistence (`0004_v392_notifications`), `/api/v1/notifications*` endpoints, and `<NotificationBell />` in `AppShell.tsx` replacing the persistent top warning strip on Home.
  - Implements exponential backoff per dismissal (`1d/3d` urgent, `3d/7d` connected stale, `14d/30d` manual/actions), auto-muting at 3 dismissals unless status materially escalates (fingerprint change resurfaces immediately), active display cap of `8`, and **Active** / **Snoozed & Muted** tabs with **Restore**.
- **Live 1-Token Local AI Inference Probe & 1-Step Resolution CTAs:**
  - Extended `/api/v1/system/llm/test` with a lightweight 1-token inference probe (`/api/chat` `num_predict: 1` / `/chat/completions` `max_tokens: 1`) so broken MLX/runner pipes are caught immediately (`inference_ok: false`).
  - Added local-only `POST /api/v1/system/llm/restart` (`403` in remote mode, `shell=False`), `last_error` surfacing in Advisor grounding traces, and 1-step **Restart Local AI** / **Restart Local AI & Retry** CTAs across Settings, Advisor, and Notifications.
- **5-Level Interactive Demo Cashflow Sankey & Organic Growth Kit:**
  - Upgraded the GitHub Pages interactive demo (`frontend/src/lib/demo/state.ts`) to a balanced 5-level (`0..4`) drillable Sankey with exact cent conservation and linked transactions, plus `docs/marketing/launch-kit.md`.

## [3.8.0] - 2026-12-05

### Added
- **Zero-Setup Local AI (Google Gemma 4 E4B Default):**
  - Switched default Local AI settings to `provider="ollama"` and `model="gemma4:e4b"` (with `gemma4:e2b` lighter option) across backend (`llm_provider.py`), frontend (`LocalLlmCard.tsx`, schemas, demo fixtures), and `README.md`.
  - Added `/api/v1/system/llm/discover` and 1-click `/api/v1/system/llm/pull` streaming progress endpoints, plus automatic loopback provisioning (`ensure_local_gemma4`, `--no-ai` opt-out) in `start.sh` and 1.5s connect timeouts for instant offline BM25 fallback.
- **Official Market Quote Providers & PolicyEngine-Synced Tax Tables:**
  - Added optional **Finnhub** and **Tiingo** official REST market data providers with configurable `FIN_QUOTE_PROVIDER` fallback chain (`finnhub -> tiingo -> yfinance -> stooq`), circuit breaker for unofficial `yfinance` endpoints, and Settings/Accounts status integration.
  - Added versioned PolicyEngine-backed Federal and California `2025–2027` JSON tax tables (`backend/app/data/tax_tables/`) and GitHub Actions sync workflow (`scripts/sync_tax_tables.py`).

### Changed & Fixed
- **CashflowSankey Overhaul:**
  - Rewrote Sankey node layout in `sankeyHelpers.ts` and `CashflowSankey.tsx` with `ResizeObserver` responsive width, dynamic `nodePadding`, exclusive right-side label lanes (preventing inter-column label collisions), 2-pass 1D vertical relaxation with subtle elbow leader lines, and clickable label hit-boxes (`pointerEvents` enabled on names, dollar amounts, and padding).
- **Continuous Solid NetWorthChart:**
  - Removed dashed line styling on historical Net Worth curves when stale accounts exist; switched gridlines and series to solid continuous strokes, added Assets/Liabilities hover tooltip breakdown, and moved stale-account status to a clean header pill (`networth-stale-pill`).
- **Stale Account Semantics & Banner Alignment:**
  - Updated `is_account_stale` in `shared.py` to exclude inactive/closed accounts and use a `35`-day monthly statement window (`MANUAL_STALE_AFTER_DAYS = 35`) for `manual` accounts vs `7` days for connected accounts.
  - Passed `acct.is_stale` into `SyncHealthBadge` on `AccountsPage` (`Stale · …` / `Manual · Stale · …`) and listed affected account names inline in Home's `OverviewPage` attention banner.
- **Packaging, Reliability & Documentation:**
  - Fixed SPA fallback so unknown `/api/*` `PUT`/`POST`/`PATCH`/`DELETE` routes return JSON `404` instead of `405`.
  - Pinned `sqlcipher3>=0.6.5` binary wheels, modularized remaining heavy modules, and clarified Plaid Limited Production OAuth bank limits and Statement Mode fallback in `README.md`.

## [3.7.0] - 2026-12-03

### Added
- **Community & Organic Discovery Scaffolding (`.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `CODE_OF_CONDUCT.md`, `docs/marketing/github-discovery-playbook.md`):**
  - Added synthetic-only YAML issue forms (`bug_report.yml`, `feature_request.yml`, `institution_parser.yml`), PR verification template, Contributor Covenant v2.1, updated `CONTRIBUTING.md`, and zero-spam GitHub discovery playbook; enabled GitHub Discussions and expanded repo topics.
- **Evolved `README.md`:**
  - Updated product story covering 50 US states + DC + Non-US and 5 filing statuses, optional loopback-only Local AI (**Gemma 3 4B** default), installable PWA (`no-store` API isolation), SQLCipher Alembic migrations, and updated modular layout.

### Changed
- **Backend & Frontend Modularization + Progressive-Disclosure Local AI UX:**
  - Split `rag_service.py` (`1,402 -> 81`-line facade) into `rag_documents.py` and `rag_preview.py`.
  - Split `planning_service.py` (`995 -> 53`-line facade) into `planning/{__init__,calendar,goals,estate_strategies}.py`.
  - Split `SettingsPage.tsx` (`1,418 -> 211` lines) into `TaxDefaultsCard`, `LocalLlmCard` (simplified **Off / On** switch, plain-English model picker, collapsed **Advanced Server Settings** drawer), `BackupSyncCard`, `PrivacyEgressCard`, and `FinanceAuditCard`.
  - Extracted `YtdModelSuggestionsPanel`, `CashflowWaterfallStrip`, and `InvestmentAllocationsCard` from `CashflowModeler.tsx` (`1,526 -> 1,099` lines).

## [3.6.0] - 2026-12-02

### Added
- **SQLCipher-Safe Alembic Migrations (`backend/alembic/`, `backend/alembic.ini`, `backend/app/db/migrate.py`):**
  - Configured Alembic with `render_as_batch=True` and `compare_type=True`, disabled offline mode, and wired `ensure_schema()` to auto-stamp existing `schema_migrations` vaults and run `alembic.command.upgrade(..., "head")` strictly against the already-unlocked SQLCipher connection in `VaultRuntime`.
- **Installable PWA Phase 1 & Mobile Responsive Polish (`frontend/public/manifest.webmanifest`, `frontend/public/sw.js`, `frontend/src/lib/pwa.ts`, `frontend/index.html`):**
  - Added static-only Service Worker that strictly bypasses `/api/*`, `navigate`/HTML, non-GET, cross-origin, and `Cache-Control: no-store`/`private` responses, and purges static caches on vault lock.
  - Polished mobile (`360x800` / `390x844`) layouts in `AppShell.tsx`, `SegmentedControl.tsx`, `TransactionsPage.tsx`, and `DocumentsPage.tsx` with `>=44px` touch targets and zero horizontal overflow.

### Changed
- **Backend & Demo API Monolith Splits:**
  - Decomposed `backend/app/services/document_pipeline.py` into `ingestion/{extractors,postprocess,router}.py` behind a backward-compatible facade.
  - Decomposed `backend/app/services/cashflow_service.py` into `cashflow/{flex_budget,recurring,insights}.py` behind a backward-compatible facade.
  - Split `frontend/src/lib/demo-api.ts` (55-line facade) into `frontend/src/lib/demo/{fixtures,state,routes/*}.ts`.

## [3.5.0] - 2026-12-02

### Added
- **50-State + DC + Non-US Multi-Filer Tax Engine (`backend/app/services/tax_tables.py`, `tax_service.py`, `routers/tax.py`, `routers/household.py`, `frontend/src/features/tax/TaxPage.tsx`, `SettingsPage.tsx`):**
  - Replaced hardcoded CA MFJ tax logic with data-driven 2026 tables for all 50 US states + DC + `NONE` and all 5 filing statuses (`single`, `mfj`, `mfs`, `hoh`, `non_us`), preserving exact 2026 CA MFJ parity.
  - Added household tax defaults (`default_filing_status`, `default_tax_state`, `PATCH /api/v1/household/tax-defaults`), `GET /api/v1/tax/jurisdictions`, dynamic Advisor/Calendar/Strategy/MCP labels, and scoped HSA non-conformity alerts (`CA` and `NJ` only).
- **Extensible Local LLM Provider with `gemma3:4b` Default (`backend/app/services/llm_provider.py`, `routers/system.py`, `SettingsPage.tsx`):**
  - Added loopback-only (`127.0.0.1` / `localhost` / `::1`) local LLM configuration (`disabled` | `ollama` | `openai_compat`) defaulting to `gemma3:4b`, model discovery (`POST /api/v1/system/llm/test`), strict egress-monitor integration, and `FIN_OLLAMA_MODEL` backward compatibility.
- **Architecture & Maintenance Roadmap (`docs/architecture/adr-005-multi-device-sync-and-mobile.md`, `adr-006-modularization-and-alembic-migrations.md`):**
  - Documented 3-phase E2E-encrypted multi-device sync & native mobile architecture (ADR-005) and SQLCipher-safe Alembic transition & monolith split plan (ADR-006).

### Changed
- **Modularization:** Extracted `backend/app/services/rag_search.py` from `rag_service.py` and split `frontend/src/types/api.ts` (2,427 lines -> 10-line barrel) into 9 domain schema modules under `frontend/src/types/schemas/*`.
- **Remote Security Hardening (included from `bf86af8`):** 60s JWKS refresh cooldown off the asyncio event loop (`cf_access.py`) and right-to-left `X-Forwarded-For` / `CF-Connecting-IP` parsing (`main.py`).

## [3.4.0] - 2026-12-02

### Changed
- **Structural Modularization Across Backend & Frontend Monoliths (`backend/app/services/analytics/`, `backend/app/services/`, `frontend/src/features/`):**
  - Split `cashflow_sankey.py` (`2,382 -> 807` lines) into `cashflow_plan.py` (`458` lines), `cashflow_flows.py` (`945` lines), and `cashflow_audit.py` (`278` lines) behind 100% backward-compatible re-exports.
  - Split `net_worth.py` (`2,239 -> 840` lines) into `net_worth_guards.py` (`495` lines), `net_worth_intraday.py` (`636` lines), and `net_worth_breakdown.py` (`388` lines) behind full compatibility facades.
  - Split `plaid_service.py` (`1,837 -> 1,019` lines) into `plaid_config.py` (`873` lines) + sync facade cleanly preserving existing test hooks.
  - Extracted `CrashAnomalyBanner.tsx`, `OverviewAccountsWidget.tsx`, `OverviewNetWorthDetails.tsx`, and `OverviewHistoryModals.tsx` from `OverviewPage.tsx` (`1,980 -> 1,312` lines).
  - Extracted `CategorizationRulesModal.tsx` and `TransactionsBulkBar.tsx` from `TransactionsPage.tsx` (`1,824 -> 1,011` lines).
- **Security, Remote Proxy, Schema Versioning & Repo Hygiene (`v3.3.2` review mitigations included in `v3.4.0`):**
  - Throttled `AuthSession.last_active_at` DB commits (`>= min(60s, idle_timeout // 2)`), added `FIN_TRUSTED_PROXY_CIDRS` + Render VPC trusted-proxy handling, and wired RS256 JWKS verification in `backend/app/security/cf_access.py`.
  - Expanded `ruff` CI rules (`E, F, W, B, UP, S`), switched `xlsx_parser.py` to `defusedxml.ElementTree`, synced `fin-mcp` version to `Settings().app_version`, updated `Makefile` for Linux portability, added idempotent `schema_migrations` tracking in `migrate.py`, and offloaded `fin-demo.mp4` (`14.7 MB`) from git tracking to Release assets.

## [3.3.1] - 2026-11-30

### Fixed
- **Performance Optimizations, Latency SLOs, Monthly Plan Cashflow % Fix, SQLite Lock & Stale-Chunk Fixes, and Non-PDF Preview Fix (`backend/app/services/analytics/cashflow_sankey.py`, `backend/app/services/market_data.py`, `backend/app/db/engine.py`, `backend/app/main.py`, `backend/app/services/projection_service.py`, `scripts/benchmark_fin.py`, `frontend/src/components/charts/CashflowSankey.tsx`, `frontend/src/components/ui/DocumentPreviewModal.tsx`, `frontend/src/App.tsx`)**:
  - Fixed Monthly Plan Sankey `pct_of_income_bps` & `income_total_minor` using `sankey_total_inflow` (`inflow_total + tapped + employer_match_total`) and `safeDenom` in `CashflowSankey.tsx` so no node exceeds `100.0%`.
  - Added 15s state-stamped `_CASHFLOW_SUMMARY_CACHE`, `_FORECAST_CACHE`, and `_MONTE_CARLO_CACHE`, non-blocking SWR intraday fetching (`default_intraday_fetcher` with `_INTRADAY_CACHE_LOCK` / `_INTRADAY_IN_FLIGHT`), non-market ticker filtering (`CUR:USD`, `MY529-PLAN`, multi-dot trust codes), `db.rollback()` before quote network I/O, `timeout=15.0` / `PRAGMA busy_timeout = 15000`, `no-cache, no-store, must-revalidate` on SPA HTML, and 18-view `LATENCY_SLOS_MS` (`--check-slos`) in `scripts/benchmark_fin.py`.
  - Fixed `DocumentPreviewModal.tsx` for images (`<img>`), binary office/archives (`.xlsx`/`.docx`/`.zip` extracted-text fallback without raw ZIP bytes), CSV/TSV (BOM + tab), pretty-printed JSON, sandboxed HTML `<iframe sandbox="" srcDoc>`, and added a visible Suspense loading indicator in `App.tsx`.
- **Tests (`backend/tests/test_v331_perf_slos_and_plan_pct.py`, `frontend/src/components/ui/__tests__/DocumentPreviewModal.test.tsx`, `frontend/src/features/cashflow/__tests__/CashflowPage.test.tsx`)**: Added backend SLO/SWR/Plan-% tests and Vitest non-PDF preview & Monthly Plan fallback tests.

## [3.3.0] - 2026-11-30

### Changed
- **Deep Performance Overhaul, Code-Splitting, Composite SQLite Indexes, N+1 Elimination & Synthetic Benchmark Harness (`backend/app/db/models.py`, `backend/app/db/migrate.py`, `backend/app/services/analytics/net_worth.py`, `scripts/benchmark_fin.py`, `frontend/vite.config.mjs`, `frontend/scripts/build.mjs`, `frontend/src/lib/demo-mode.ts`, `frontend/src/App.tsx`)**:
  - Added 4 composite SQLite indexes (`ix_tx_account_posted_status`, `ix_bsnap_account_date`, `ix_holding_account_sec`, `ix_tx_parent_id`) in ORM `__table_args__` and `ensure_schema`.
  - Replaced per-account SQL queries in `_guarded_today_account_balances` with 2 batched `IN (acc_ids)` queries (`BalanceSnapshot` + `Transaction`), preserving 100% identical anomaly-detection math.
  - Added executable 100% synthetic `scripts/benchmark_fin.py` (`--json` support) measuring Unlock+Boot and cold/warm latencies across 11 endpoints.
  - Added Rollup `manualChunks` vendor splitting (`vendor-react`, `vendor-query`, `vendor-charts`, `vendor-icons`, `vendor-zod`), extracted `demo-mode.ts` (`<1 KB`) and dynamically imported `demo-api.ts` only when `isBrowserDemoMode()` is true, and lazy-loaded `OverviewPage` and `QuickAddModal` (`~91%` reduction in main `index-*.js` from `1,162,660 B` to `105,887 B`).
- **Tests (`backend/tests/test_v330_perf_batching.py`)**: Verified batched `_guarded_today_account_balances` parity and composite indexes.

## [3.2.2] - 2026-11-30

### Fixed
- **Real-World Whole-Dollar IRS Form 1040 / CA Form 540 Extraction, Cover-Letter Tax Year Bug & Auto Cache Upgrade (`backend/app/services/tax_packet_parser.py`, `backend/app/services/rag_service.py`, `backend/app/services/tax_service.py`, `backend/app/services/pending_actions_service.py`)**:
  - Upgraded `tax_packet_parser.py` to `TAX_PACKET_PARSER_VERSION = 2` with `_extract_tax_line_money` (supporting whole-dollar comma-formatted integers and `.00` cents across up to 140-char dot-leaders and single-line wraps, while ignoring bare 4-digit years and 1–2 digit IRS/FTB line numbers) and IRS Form 1040 / CA Form 540 line-number patterns.
  - Added `_resolve_tax_year` prioritizing Form 1040/540 sub-doc pages and tax filename/title years ahead of generic CPA cover-letter dates (`April 14, 2026`).
  - Added automatic `v1 -> v2` cache upgrade in `ensure_tax_packet_parsed` (re-indexing `sub_document` chunks and syncing next-year safe harbors) and broadened `tax_service.py` / `pending_actions_service.py` document lookup to `category == "tax_returns"` or `tax`/`1040`/`540` title/filename.
- **Tests (`backend/tests/test_v227_tax_packet_subdocs.py`)**: Added `test_whole_dollar_irs_1040_ca_540_cover_letter_and_v1_cache_upgrade`.

## [3.2.1] - 2026-11-29

### Fixed
- **Mobile Web Top-Bar Cut-Off Fix, Mobile "More" Sheet & Clean Default Overview Hero (`frontend/src/components/layout/AppShell.tsx`, `frontend/src/features/overview/OverviewPage.tsx`)**:
  - Updated mobile sticky header to icon-only `<FinBrandMark size="sm" showWordmark={false} />`, concise `< sm` route title, and compact icon-only action cluster (`Search`, `Privacy`, `+`, `Lock`) eliminating 360px–430px clipping.
  - Updated mobile bottom nav to `Overview | Accounts | Portfolio | Cashflow | More` (`mobile-more-btn`) opening `mobile-more-sheet` with 1-tap Taxes, Plan, Vault, Checklist (badge), Household, Settings, and Light/Dark Theme toggle.
  - Reordered Overview Net Worth Hero card with `NET WORTH [scope]` header + mobile `Options` toggle (`nw-mobile-controls-toggle` / `nw-chart-controls-drawer`), Hero `$` figure + badges immediately below header, `NetWorthChart` front and center, full-width `Today..ALL` bar below chart, and `Assets / Liabilities` + untracked strip.
- **Tests (`frontend/src/components/layout/__tests__/AppShell.test.tsx`, `frontend/src/features/overview/__tests__/OverviewCustomize.test.tsx`)**: Extended Vitest coverage for mobile top-bar, More sheet, and Overview hero/controls drawer.

## [3.2.0] - 2026-11-29

### Added
- **Encrypted Receipts, Local Bayes Auto-Categorizer, Loan Amortization Simulator, Overview Drag-and-Drop & GitHub Positioning (`backend/app/services/bayes_categorizer.py`, `backend/app/services/analytics/loan_amortization.py`, `backend/app/routers/transactions.py`, `backend/app/routers/accounts.py`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/features/transactions/TransactionsPage.tsx`, `frontend/src/features/accounts/LoanAmortizationModal.tsx`, `README.md`)**:
  - Added `Transaction.receipt_document_id` with encrypted multipart receipt upload (`.pdf`/`.png`/`.jpg`/`.jpeg`/`.webp`) or visible `document_id` linking (`POST/DELETE /api/v1/transactions/{tx_id}/receipt`, SEC-03 guarded) and TransactionsPage Attach Receipt / Receipt pill UI.
  - Added pure-Python Laplace-smoothed Multinomial Naive Bayes auto-categorizer (`GET /api/v1/transactions/suggest-categories`, `POST /api/v1/transactions/auto-categorize`) excluding `removed`/`split_parent` rows, plus **Smart Suggest (Bayes)** UI.
  - Added exact `Decimal` `ROUND_HALF_EVEN` loan/mortgage amortization engine (`compute_loan_amortization`, `GET /api/v1/accounts/{account_id}/amortization`) with `apr_bps == 0` support, negative-amortization guard, extra-payment `months_saved`/`interest_saved_minor`, and `LoanAmortizationModal.tsx` simulator.
  - Added native HTML5 drag-and-drop widget reordering in Overview Customize Mode and updated `README.md` with `"Sure's UX. Beancount's Math. Zero Cloud. Built-In Tax & Quant Engine."` + `"What Fin Does That Sure Doesn't"`.
- **Tests (`backend/tests/test_v320_receipts_bayes_amortization.py`, `frontend/src/features/accounts/__tests__/LoanAmortization.test.tsx`, `TransactionsPowerTools.test.tsx`, `OverviewCustomize.test.tsx`, `demo-api.test.ts`)**: Added backend and Vitest coverage.

## [3.1.0] - 2026-11-29

### Added
- **Sure-Grade UX, Dashboard Customization, Split Transactions, Bulk Edit + Tags + Category Manager, Visual `IF/THEN` Rules & Offline Merchant Badges (`backend/app/routers/transactions.py`, `backend/app/routers/rules.py`, `backend/app/services/rules_service.py`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/features/transactions/TransactionsPage.tsx`, `frontend/src/components/ui/MerchantBadge.tsx`)**:
  - Added `POST/DELETE /api/v1/transactions/{tx_id}/split` with exact-penny conservation, `status="split_parent"` double-count exclusion across all 33 queries, `tags_json`, `POST /api/v1/transactions/bulk` (SEC-03 scoped), custom category CRUD (`POST/PATCH/DELETE /api/v1/categories`), and ordered `IF / THEN` rules (`stop_processing`, `PATCH /api/v1/rules/{rule_id}`, `PUT /api/v1/rules/reorder`).
  - Added Overview **Customize** mode (`dashboardOrder`, `hiddenDashboardWidgets` in `ui-store.ts`), Split Transaction modal (`SplitTransactionModal.tsx`), Bulk Action bar (`tx-bulk-bar`), inline tag chips & Category Manager modal (`CategoryManagerModal.tsx`), Visual `IF / THEN` Rules Builder, and zero-egress offline `MerchantBadge.tsx` (39 curated merchants + deterministic hash fallback).
- **Tests (`backend/tests/test_v310_sure_power_tools.py`, `frontend/src/features/transactions/__tests__/TransactionsPowerTools.test.tsx`, `frontend/src/features/overview/__tests__/OverviewCustomize.test.tsx`, `frontend/src/lib/__tests__/demo-api.test.ts`)**: Added backend and Vitest coverage.

## [3.0.1] - 2026-11-29

### Fixed
- **2025 Filed Return Tax Dues, W-2 Prompt Suppression, Default-Collapsed Sub-Documents & Cashflow Dark Mode Bar Contrast (`backend/app/services/tax_service.py`, `backend/app/services/pending_actions_service.py`, `frontend/src/components/widgets/TaxPacketViewer.tsx`, `frontend/src/features/tax/TaxPage.tsx`, `frontend/src/features/cashflow/CashflowPage.tsx`, `frontend/src/index.css`)**:
  - Updated `compute_tax_estimate` to resolve `filed_return` before finalizing `missing`/`status`/`data_source`, populating Federal & CA liabilities, withholding, and net balance due from `filed_return["actuals"]` with `status="ready"` and `data_source="filed_return"` when no paystubs exist.
  - Suppressed `upload-ytd-paystub-{year}-*` checklist items and `expect_partner_income` pending actions for years covered by a filed `tax_returns` document while preserving prompts for unfiled years (`2026`).
  - Default-collapsed `TaxSubDocumentsList` (`defaultExpanded={false}`) on `TaxPage` with category summary bar, `Inspect All` button (`expand-tax-subdocs-btn`), search filter, suppressed `tax-needs-setup-banner` when `filed_return != null`, and added `Derived from Filed {taxYear} Return Actuals` badge.
  - Fixed Cashflow `Category Bars` dark-mode track/fill/label contrast in `index.css`, `App.tsx` (`data-theme`), and `CashflowPage.tsx`.
- **Tests (`backend/tests/test_v227_tax_packet_subdocs.py`, `frontend/src/features/tax/__tests__/TaxPage.test.tsx`, `frontend/src/features/cashflow/__tests__/CashflowPage.test.tsx`)**: Added backend and Vitest coverage.

## [3.0.0] - 2026-11-29

### Added
- **Encrypted Vault Backup / iCloud & Syncthing Sync Folder & Native macOS Desktop App Packaging (`backend/app/services/backup_service.py`, `backend/app/routers/system.py`, `backend/app/desktop.py`, `scripts/build_macos_app.sh`, `docs/DESKTOP_BUILD.md`, `frontend/src/features/settings/SettingsPage.tsx`)**:
  - Added configurable encrypted vault backup folder (`0700` dir / `0600` files, system-dir & traversal guards), `create_sync_encrypted_backup` (SQLCipher `VACUUM INTO`/checkpoint, ciphertext header check `!= b"SQLite format 3"`, wrapped `vault.key.json` + `manifest.json` in `.finbackup` tar.gz + `AuditLog`), `verify_sync_encrypted_backup` (tar traversal/symlink guard, SHA-256 parity, ciphertext check), and `/api/v1/system/backups*` endpoints.
  - Added `fin-desktop` launcher (`backend/app/desktop.py`, PyInstaller `_MEIPASS` resolution, `127.0.0.1:8420` `uvicorn` + `pywebview`/browser fallback), `scripts/build_macos_app.sh` (`.app`/`.dmg` packager), and `docs/DESKTOP_BUILD.md`.
  - Added Settings **Encrypted Vault Backup & Sync Folder (iCloud / Syncthing)** card (`vault-backup-card`) with backup folder config, **Create Encrypted Backup**, and **Verify Integrity** actions + `demo-api.ts` handlers.
- **Tests (`backend/tests/test_v300_backup_and_desktop.py`, `frontend/src/features/settings/__tests__/SettingsPage.test.tsx`, `frontend/src/lib/__tests__/demo-api.test.ts`)**: Added backend and Vitest coverage for encrypted backups, tamper detection, desktop launch config, and UI backup/verify flows.

## [2.31.0] - 2026-11-29

### Added
- **Quantitative Portfolio Analytics, Household TLH/Wash-Sale Guard, Monte Carlo Fan Chart & Local MCP Server (`backend/app/services/analytics/portfolio_quant.py`, `backend/app/routers/portfolio.py`, `backend/app/services/projection_service.py`, `backend/app/routers/projections.py`, `backend/app/mcp_server.py`, `backend/app/services/rag_service.py`, `frontend/src/features/portfolio/PortfolioPage.tsx`, `frontend/src/features/forecast/ForecastPage.tsx`)**:
  - Added `compute_portfolio_quant_analytics` and `GET /api/v1/portfolio/analytics` with exact `Decimal` TWRR, bounded Newton-Raphson XIRR, `SPY`/`VTI` benchmark comparison (respecting `strict_offline_mode`), projected annual dividends & yield, and Household TLH scanning taxable equity losses `>= $100` against all household accounts (Mine + Partner, including IRA/401k/Roth/Taxable) for +/-30-day buys/vests.
  - Added `compute_monte_carlo_forecast` (`random.Random(42)`, 500 log-normal paths, monotonic `p10 <= p25 <= p50 <= p75 <= p90`) and `GET /api/v1/projections/monte-carlo`, plus Recharts P10/P50/P90 fan chart in `ForecastPage.tsx`.
  - Added stdlib JSON-RPC 2.0 stdio MCP server (`backend/app/mcp_server.py`, `fin-mcp` script, strictly `127.0.0.1:8420` read-only tools) and optional localhost-only `FIN_OLLAMA_MODEL` synthesis in `ask_documents` with deterministic BM25 fallback.
- **Tests (`backend/tests/test_v231_quant_mc_mcp.py`, `frontend/src/features/portfolio/__tests__/PortfolioPage.test.tsx`, `frontend/src/features/forecast/__tests__/ForecastPage.test.tsx`, `frontend/src/lib/__tests__/demo-api.test.ts`)**: Added backend and Vitest coverage.

## [2.30.0] - 2026-11-29

### Added
- **Calm 8-Workspace Navigation, Unified Cashflow/Plan Tabs, `⌘K` Command Palette & URL Deep Links (`frontend/src/components/layout/AppShell.tsx`, `frontend/src/components/ui/CommandPalette.tsx`, `frontend/src/features/cashflow/CashflowPage.tsx`, `frontend/src/features/forecast/ForecastPage.tsx`, `frontend/src/App.tsx`, `frontend/src/lib/route-prefetch.ts`)**:
  - Consolidated 15 sidebar routes into 8 primary workspaces (`Overview`, `Accounts`, `Portfolio`, `Cashflow`, `Taxes`, `Plan`, `Vault`, `Checklist`) plus `Household` and `Settings` in the sidebar footer, preserving all 15 `NavRoute` values and legacy URLs (`transactions`, `calendar` -> `Cashflow`; `strategies`, `credit`, `advisor` -> `Plan`).
  - Added global `⌘K` Command Palette (`CommandPalette.tsx`) with keyboard navigation across workspaces, sub-tabs, Tax Years (`2025`/`2026`), cached accounts, Vault jump, and quick actions (`Privacy Mode`, `Theme`, `Lock Vault`).
  - Added URL deep links (`/tax/2025`, `/tax/2026`, `/accounts/:id`, `/documents/:id`, `/plan`, `/vault`, `/taxes`, and legacy routes) and expanded `prefetchRouteData` for `Cashflow` and `Plan`.
- **Tests (`frontend/src/components/ui/__tests__/CommandPalette.test.tsx`, `frontend/src/components/layout/__tests__/AppShell.test.tsx`, `frontend/src/lib/__tests__/route-prefetch.test.ts`)**: Added Vitest coverage for Command Palette, 8-workspace sidebar + footer utilities, and prefetching.

## [2.29.0] - 2026-11-29

### Added
- **Autonomous Daemon, Multi-Provider Market Data & Privacy Egress Monitor (`backend/app/services/egress_monitor.py`, `backend/app/services/autonomous_scheduler.py`, `backend/app/services/market_data.py`, `backend/app/routers/system.py`, `frontend/src/features/settings/SettingsPage.tsx`, `frontend/src/lib/sse.ts`)**:
  - Added thread-safe `egress_monitor` (`deque(maxlen=200)`) enforcing an outbound allowlist (`*.plaid.com`, Yahoo Finance, `stooq.com`, `api.coingecko.com`, `127.0.0.1`, `localhost`) and persistent `strict_offline_mode` toggle (`GET/PUT /api/v1/system/privacy-egress`) wired into `market_data.py`, `plaid_service.py`, and `connectors.py`.
  - Added `yfinance` -> Stooq CSV -> CoinGecko multi-provider quote fallback chain in `market_data.py`.
  - Added `AutonomousScheduler` (`watchdog>=5.0.0`) wired into FastAPI `lifespan` (Market-Hours 60s quotes, 30m Plaid sync check respecting 7-day non-OAuth 2FA cooldown, `~/FinInbox` watchdog watcher, auto-pausing on vault lock, `GET /api/v1/system/scheduler-status`) and SSE cache invalidation in `sse.ts`.
  - Added Settings **Privacy & Network Egress Monitor** and **Autonomous Background Daemon** cards (`SettingsPage.tsx`) plus demo-api handlers.
- **Tests (`backend/tests/test_v229_autonomy_egress.py`, `frontend/src/features/settings/__tests__/SettingsPage.test.tsx`, `frontend/src/lib/__tests__/demo-api.test.ts`)**: Added backend and Vitest coverage.

## [2.28.0] - 2026-11-29

### Added
- **Open-Source Launch Readiness, Packaging Hygiene, Privacy Input Sanitization & Zero-Download Browser Demo (`.gitignore`, `frontend/src/features/vault/VaultGate.tsx`, `backend/pyproject.toml`, `Dockerfile`, `.github/workflows/ci.yml`, `.github/workflows/pages.yml`, `README.md`, `frontend/src/components/ui/CurrencyInput.tsx`, `frontend/src/lib/demo-api.ts`)**:
  - Anchored `/vault/` in `.gitignore` and tracked `frontend/src/features/vault/VaultGate.tsx` (with optional `onStartDemo` + `"Explore Interactive Demo (No Setup Required)"` button).
  - Moved `httpx` to core dependencies, `playwright` to optional `browser` extra, removed unused `alembic`, added `ruff` dev/CI lint gate (`E9,F63,F7,F82`), pinned `pnpm@10.28.2` in `Dockerfile`, added `.github/workflows/pages.yml`, and updated `README.md` with Plaid BYOK primary positioning, Ecosystem Comparison, and Browser Demo docs.
  - Masked monetary/sensitive inputs (`CurrencyInput` `sensitive=true`, `NumberInput`/`TextInput` `sensitive=false`) with `type="password"` + `data-privacy-masked="true"` when `privacyMode` is enabled.
  - Added zero-download interactive browser demo (`demo-api.ts` with 100% synthetic `Alex & Jordan Chen` household data, `api-client.ts`, `sse.ts`, `App.tsx` boot bypass & Exit Demo banner, `VITE_BASE_PATH` support in `vite.config.mjs` & `scripts/build.mjs`).
- **Tests (`frontend/src/components/ui/__tests__/CurrencyInput.privacy.test.tsx`, `frontend/src/lib/__tests__/demo-api.test.ts`)**: Added Vitest coverage for Privacy Mode input masking and Zod-validated demo API responses.

## [2.27.0] - 2026-11-29

### Added
- **Comprehensive Tax Packet Sub-Document Parser, Sub-Document Citations & Tax 2025 Linking (`backend/app/services/tax_packet_parser.py`, `backend/app/services/rag_service.py`, `backend/app/routers/documents.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/tax_service.py`, `frontend/src/components/widgets/TaxPacketViewer.tsx`, `frontend/src/features/tax/TaxPage.tsx`, `frontend/src/features/documents/DocumentsPage.tsx`, `frontend/src/components/ui/VaultAskBar.tsx`)**:
  - Added multi-form page-level tax packet parser (`Form 1040`, Schedules, `8949`, `8889`, `6251`, `8959`, `8960`, `1116`, `8606`, `8812`/`2441`, `CA Form 540`/Schedules/`5805`, `W-2`, `1099-*`, `1098*`, `5498*`, `K-1`, `1095-*`, RSU) with contiguous sub-document grouping, integer-minor actuals, bps effective rates, 110% safe harbors, and citation-backed insights.
  - Indexed `source_type="sub_document"` chunks (`score *= 1.35` boost, `citation_label`, `page_start`), added `GET /api/v1/documents/{doc_id}/sub-documents`, linked `tax_returns` packets to `TaxProfile(tax_year=filing_year)` and `TaxProfile(tax_year=filing_year + 1)` prior-year safe harbors, and returned `filed_return` from `compute_tax_estimate`.
  - Added Tax 2025 `Filed {taxYear} Tax Return & Supporting Packet` card (`TaxPage.tsx`), `Sub-Documents & Insights` drawer + `Linked to Tax {year}` badge (`DocumentsPage.tsx`), and sub-document citations in `VaultAskBar.tsx`.
- **Tests (`backend/tests/test_v227_tax_packet_subdocs.py`, `frontend/src/features/tax/__tests__/TaxPage.test.tsx`, `frontend/src/features/documents/__tests__/DocumentsPage.test.tsx`)**: Added backend multi-page tax packet and Vitest UI/citation coverage.

## [2.26.8] - 2026-11-29

### Fixed
- **Exact Parity Between `Today` (`1D`) Net Worth Graph & `Today` Card Badge (`backend/app/services/analytics/net_worth.py`)**:
  - Updated `_build_intraday_points` for `range_key == "1D"` to anchor `start_assets = guarded_today_assets - realtime_day_change_minor` and `start_liab = guarded_today_liab` on offline/weekend/holiday/pre-market timelines when `live_priced_count > 0` or `realtime_day_change_minor != 0`, and prepend a `09:25:00` previous-close baseline on live trading-day bars so `points[-1]["net_worth_minor"] - points[0]["net_worth_minor"] == realtime["day_change_minor"]` to the exact cent.
  - Updated `compute_net_worth_date_breakdown` for `target_date == today` to ignore stale non-today `1D` bars and use `today_val - rt_acc_day_change[acc.id]` for `live_holdings` accounts in `intraday_interpolated`.
- **Tests (`backend/tests/test_v226_net_worth_granularity.py`)**: Added `test_1d_today_graph_exact_parity_with_realtime_day_change` covering positive/negative `day_change_minor`, breakdown parity, and live gap-down open with `09:25:00` baseline.

## [2.26.7] - 2026-11-29

### Fixed
- **Anchor `Today` (`1D`) & `1W` Net Worth Graphs to Today's Date on Weekends & Holidays (`backend/app/services/analytics/net_worth.py`)**:
  - Updated `_build_intraday_points` so `range_key == "1D"` only uses market bars from `today` (`max(ts[:10] for ts in all_ts) == today.isoformat()`), falling back to the 79-point `today` (`09:30–16:00`, 5m) timeline anchored to `guarded_today_nw` on weekends/holidays/pre-market.
  - Updated `range_key == "1W"` to append 4-hourly carry-forward points through `today` whenever `last_bar_dt.date() < today`, interpolating cash/credit changes from `daily_points` and anchoring the final point to exact `guarded_today_assets`, `guarded_today_liab`, and `guarded_today_nw`.
- **Tests (`backend/tests/test_v226_net_worth_granularity.py`)**: Added synthetic Friday-bar weekend/holiday regression test for `1D` and `1W`.

## [2.26.6] - 2026-11-29

### Fixed
- **`my529` Custodian Precedence, 401(k) Isolation & Re-Link Cleanup (`backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/rag_service.py`, `backend/app/services/analytics/`, `backend/app/services/finance_audit_service.py`)**:
  - Prioritized `my529`, `utah educational`, `uesp`, and `healthequity` via `_CUSTODIAN_PRIORITY_KEYWORDS` ahead of underlying fund brands (`vanguard`, `fidelity`, `schwab`) in `detect_institution`.
  - Restricted auto-matching in `_match_owned_account` (`linked_account_id` omitted) so 529/education statements match `education` accounts only and HSA statements match `hsa` accounts only.
  - Purged stale `MY529-*` (`quote_source="statement"`) holdings from `prev_account_id` on `link_document_account` re-link, added `_is_misplaced_my529_holding` read-only self-healing guards in `compute_portfolio`, `_holdings_sum_by_account`, `compute_realtime_net_worth`, and `_build_intraday_points`, and added Finance Audit check #13 `portfolio_no_misplaced_529_holdings`.
- **Tests (`backend/tests/test_v226_my529_isolation.py`, `backend/tests/test_v224_finance_audit.py`, `tests/invariants/test_first_principles_finance_audit.py`)**: Added `my529` isolation, re-link cleanup, and 13-check audit coverage.

## [2.26.5] - 2026-11-29

### Fixed
- **Cashflow Sankey Bank-Account Retained Cash Routing & Strict Balance-Sheet Conservation (`backend/app/services/analytics/cashflow_sankey.py`)**:
  - Added `_allocate_retained_cash_to_bank_accounts` routing retained surplus proportionally across depository bank accounts with positive period net accumulation (largest-remainder rounding), else primary checking / highest-balance depository account, else `"Cash Reserve"` (zero `"Unallocated Cash"` nodes).
  - Updated Actual mode (`compute_cashflow_summary`), Plan mode (`_build_plan_cashflow_summary`), and Account-Flow DAG (`compute_account_flow_graph`, `af-ret-{acc.id}`) so every intermediate node satisfies `in_sum == node["amount_minor"] == out_sum` and `sum(sources) == sum(sinks)`, verified by `_verify_sankey_balance_sheet`.
- **Tests (`backend/tests/test_v226_sankey_balance_sheet.py`, `test_v216_sankey_taxonomy_and_dedup.py`, `test_v28_rsu_and_funding_flows.py`, `test_v219_model_sankey_bridge.py`, `test_v27_account_flow_graph.py`, `tests/invariants/test_v219_model_sankey_invariants.py`)**: Updated Sankey assertions and added Actual/Plan/Account-Flow balance-sheet conservation tests.

## [2.26.4] - 2026-11-29

### Added
- **Timestamp-Exact Intraday Net Worth Breakdown & App-Wide Low-Latency Page Loads / Smooth Transitions (`backend/app/routers/net_worth.py`, `backend/app/services/analytics/net_worth.py`, `backend/app/db/engine.py`, `backend/app/main.py`, `frontend/src/components/charts/NetWorthChart.tsx`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/lib/route-prefetch.ts`, `frontend/src/App.tsx`, `frontend/src/components/layout/AppShell.tsx`)**:
  - Updated `GET /api/v1/net-worth/breakdown` and `compute_net_worth_date_breakdown` to support ISO timestamps `YYYY-MM-DDTHH:MM:SS` (`intraday_quote` and `intraday_interpolated` sources), matching intraday chart math.
  - Replaced `NullPool` with `QueuePool(pool_size=8, max_overflow=12, pool_recycle=1800)` + WAL-safe PRAGMAs (`synchronous = NORMAL`, `cache_size = -16000`, `temp_store = MEMORY`) while preserving `VaultRuntime.close()` `engine.dispose()`.
  - Added `_SSESafeGZipMiddleware(minimum_size=1024)` (bypassing `/api/v1/events/stream`) and `Cache-Control: public, max-age=31536000, immutable` on `/assets/` while preserving `Cache-Control: no-store` on `/api/*`.
  - Preserved full `pt.date` on breakdown point selection, added `startTransition` navigation, `staleTime: 60_000` / `gcTime: 10 * 60_000`, `prefetchRouteData` on sidebar hover/focus, `requestIdleCallback` chunk warmup, and `scrollbar-gutter: stable`.
- **Tests (`backend/tests/test_v226_performance.py`, `frontend/src/components/charts/__tests__/NetWorthChart.test.tsx`, `frontend/src/lib/__tests__/route-prefetch.test.ts`)**: Added backend and Vitest coverage.

## [2.26.3] - 2026-11-29

### Added
- **High-Density Short Windows, LTTB Intelligent Sampling & Instant Range Toggling (`backend/app/services/market_data.py`, `backend/app/services/analytics/net_worth.py`, `backend/app/routers/net_worth.py`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/components/charts/NetWorthChart.tsx`)**:
  - Shared `5d`/`5m` intraday fetcher (`_INTRADAY_CACHE_TTL_SECONDS = 300.0`) warming `1D` (`5m`, `~78` pts) and `1W` (`15m`, `~130` pts) together, plus `79`-pt (`5m`) `1D` and `85`-pt (`2h`) `1W` offline fallbacks.
  - Added LTTB `_intelligent_sample_points` with `_RANGE_MAX_POINTS` (`100–140` pts across `1D`..`ALL`), 12h midpoint densification for `1M`, daily grid for `3M`/`6M`/`YTD`/`1Y`, and thread-safe 30s `_HISTORY_CACHE` with automatic DB state-stamp & route invalidation (`invalidate_net_worth_history_cache`).
  - Added `keepPreviousData`, `staleTime: 60_000`, background prefetching of inactive `RANGES`, `useCallback` `onSelectPoint` in `OverviewPage`, and `useMemo` for `chartData` & `yDomain` in `NetWorthChart`.
- **Tests (`backend/tests/test_v226_net_worth_granularity.py`, `frontend/src/components/charts/__tests__/NetWorthChart.test.tsx`)**: Added backend LTTB/granularity/cache tests and Vitest instant-range-switching/prefetch tests.

## [2.26.2] - 2026-11-29

### Fixed
- **Net Worth `Today` Window Label & Checklist `tasks`/`items` + `owner_display_name` Compatibility (`backend/app/services/pending_actions_service.py`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/types/api.ts`, `frontend/src/features/checklist/ChecklistPage.tsx`, `frontend/src/components/layout/AppShell.tsx`)**:
  - Added `owner_name` alongside `owner_display_name` in `_apply_state`, and `pending_count` + `items` alongside `tasks` in `get_member_checklist`.
  - Rendered `{r === '1D' ? 'Today' : r}` as the first Net Worth window button in `OverviewPage` while preserving `range=1D` API contract.
  - Updated `ChecklistItemSchema`, `ChecklistResponseSchema`, `ChecklistPage`, and `AppShell` to support both `items`/`tasks` and `owner_name`/`owner_display_name`.
- **Tests (`backend/tests/test_v222_credit_hnw_checklist.py`, `frontend/src/components/charts/__tests__/NetWorthChart.test.tsx`, `frontend/src/features/checklist/__tests__/ChecklistPage.test.tsx`)**: Added regression assertions for `Today` window button and `tasks` + `owner_display_name` checklist compatibility.

## [2.26.1] - 2026-11-29

### Fixed
- **Simplified Flat Geometric SVG Logo & Stale `"Could not match"` Clarification Suppression (`frontend/public/favicon.svg`, `frontend/src/components/ui/FinBrandMark.tsx`, `backend/app/services/pending_actions_service.py`, `backend/app/services/rag_service.py`)**:
  - Updated `favicon.svg` and `FinMonogramFallback` in `FinBrandMark.tsx` to the simplified 2-color flat geometric logo (`#0F172A`, `#FFFFFF`, `#10B981`) matching `fin-icon.png` 1:1.
  - Filtered stale `"could not match"` clarifications when `linked_account_id` is set in `pending_actions_service.py`, and stripped them immediately in `rag_service.link_document_account`.
- **Tests (`backend/tests/test_v223_xlsx_uploads.py`)**: Added regression test `test_stale_could_not_match_clarification_suppressed_when_linked`.

## [2.26.0] - 2026-11-29

### Added
- **Period-Scaled Dynamic Net Worth Y-Axis, High-Resolution `1D`/`1W`/`1M`/`1Y` Data Points & Clean `1D` Today-Only Delta Badge (`backend/app/services/market_data.py`, `backend/app/services/analytics/net_worth.py`, `frontend/src/components/charts/NetWorthChart.tsx`, `frontend/src/features/overview/OverviewPage.tsx`)**:
  - Added `default_intraday_fetcher` with 120s TTL cache (`yfinance` `5d`/`15m` for `1D`, `5d`/`60m` for `1W`, graceful `{}` on offline errors) and `_build_intraday_points` in `compute_net_worth_timeseries` & `compute_net_worth_history` (with 13-point `1D` / 29-point `1W` offline grid fallbacks and exact `points[-1] == summary` parity).
  - Increased `_build_range_dates` resolution across `1M` (daily), `3M` (every 2d), `6M`/`YTD` (every 2d), `1Y` (every 3d), and `3Y`/`5Y`/`ALL` (1st & 15th).
  - Added `computeNetWorthYDomain`, intraday X-axis/tooltip formatting (`10:30 AM` / `Nov 28 2p`), `date.slice(0, 10)` breakdown click normalization in `NetWorthChart.tsx`, and hid the duplicate `period-change-badge` on `1D` in `OverviewPage.tsx`.
- **Tests (`backend/tests/test_v226_granular_net_worth_ranges.py`, `frontend/src/components/charts/__tests__/NetWorthChart.test.tsx`)**: Added backend and Vitest coverage for intraday/range Net Worth resolution, Y-axis domain scaling, and `1D` Today-only delta badge.

## [2.25.1] - 2026-11-29

### Changed
- **`Fin - Personal Wealth` Complete Brand Alignment & Icon Rollout (`frontend/public/favicon.svg`, `frontend/index.html`, `frontend/src/components/ui/FinBrandMark.tsx`, `frontend/src/components/layout/AppShell.tsx`, `backend/app/main.py`, `backend/pyproject.toml`, `frontend/package.json`, `README.md`, `start.sh`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `docs/marketing/demo-script.md`)**:
  - Replaced `favicon.svg` with a geometric navy/emerald-to-blue SVG monogram and wired `fin-icon.png` + `Fin - Personal Wealth` title/metadata in `index.html`.
  - Added `<FinBrandMark />` with inline SVG fallback and integrated it into desktop sidebar and mobile headers in `AppShell.tsx`.
  - Unified API title, package descriptions, `README.md` hero icon/title, `start.sh`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, and `demo-script.md` to `Fin - Personal Wealth`.
- **Tests (`frontend/src/components/layout/__tests__/AppShell.test.tsx`)**: Added Vitest coverage for `FinBrandMark` and `AppShell` brand lockup/collapse behavior.

## [2.25.0] - 2026-11-29

### Added
- **Modular Analytics Package (`backend/app/services/analytics/`)**:
  - Split `portfolio_math.py` into `analytics/shared.py`, `analytics/net_worth.py`, `analytics/portfolio.py`, `analytics/cashflow_sankey.py`, and `analytics/__init__.py`, keeping `portfolio_math.py` (`128` lines) as a 100% backward-compatible facade.
- **One-Click Local Quickstart & Open-Source GitHub Readiness (`start.sh`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `.github/workflows/ci.yml`, `README.md`)**:
  - Added executable `start.sh` (`--build`, `--no-browser`, `--port`, `--host`, `--check`), `Makefile` `setup` & `test-invariants` targets, MIT `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, GitHub Actions CI workflow (`.github/workflows/ci.yml`), and hardened `.gitignore`.
  - Overhauled `README.md` with badges, embedded demo video (`docs/marketing/fin-demo.mp4` + `docs/marketing/frames/`), `./start.sh` & Docker quickstarts, step-by-step Plaid BYOK setup, `.xlsx`/`.pdf`/`.csv`/Watch Folder guide, and modular architecture map.

## [2.24.0] - 2026-11-29

### Added
- **First-Principles Finance System Audit Engine, Vault Methodology Audit & Mandatory Release Gate (`backend/app/services/finance_audit_service.py`, `backend/app/routers/system.py`, `frontend/src/features/settings/SettingsPage.tsx`, `.agent/skills/cut-release/SKILL.md`)**:
  - Added `run_first_principles_audit(db, ctx, scope="household", month=None)` evaluating 12 deterministic first-principles checks across Net Worth (`nw_cross_surface_parity`, `nw_accounting_identity`, `nw_cliff_stability`, `nw_no_zeroed_investment_accounts`), Portfolio (`portfolio_allocation_conservation`, `portfolio_account_coverage`, `portfolio_holdings_vs_balance_coherence`), Cashflow (`cashflow_sankey_conservation`, `cashflow_cross_surface_expense_parity`, `cashflow_model_identity`, `cashflow_529_not_expense`), and Goals (`goals_irs_per_participant_bounds`) with exact integer/`Decimal` math and actionable remediation hints.
  - Exposed `GET /api/v1/system/finance-audit` and added the Settings First-Principles Finance System Audit card (`Run Finance Audit`) with `SensitiveValue` masking.
  - Institutionalized `@fin-auditor` First-Principles Finance Audit Sign-Off (`[audit-pass]`) as a mandatory release gate in `.agent/skills/cut-release/SKILL.md`.
- **Tests (`backend/tests/test_v224_finance_audit.py`, `tests/invariants/test_first_principles_finance_audit.py`, `frontend/src/features/settings/__tests__/SettingsPage.test.tsx`)**: Added backend, end-to-end invariant, and Vitest coverage.

## [2.23.3] - 2026-11-29

### Fixed
- **Explicitly Linked HSA / Non-Investment Accounts on Portfolio Statements, HealthEquity `.xlsx` Column/Preamble Extraction & Non-Overflowing `my529` Connection Card Action Bar (`backend/app/services/document_pipeline.py`, `backend/app/services/plaid_service.py`, `frontend/src/features/accounts/AccountsPage.tsx`)**:
  - Updated `portfolio_statements` matching (`_match_owned_account(..., include_hsa_529=True)` and explicit `effective_link_id` fallback across any `account_class`) so HSA/529 accounts stored as `depository`/`other`/`health` are always honored.
  - Hardened `_extract_csv_holdings` to scan past up to 15 preamble rows, support HealthEquity/brokerage column aliases (`fund name`, `share price`, `balance`, etc.), and synthesize clean fund symbols when ticker is absent.
  - Updated `my529` MFA `status_message` text to reference `Switch to Statement Mode` and `Re-auth (Plaid)`, and moved recovery buttons (`reauth-conn-*`, `switch-statement-*`) into a dedicated wrapped action row (`conn-actions-*`) beneath `conn.status_message` in `AccountsPage`.
- **Tests (`backend/tests/test_v223_xlsx_uploads.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added HealthEquity `.xlsx` HSA holdings/explicit-link test and updated `AccountsPage` connection card action bar assertions.

## [2.23.2] - 2026-11-29

### Fixed
- **Full Guarded `Today` Parity in Breakdown + 60d/365d Partial-Account Cliff Filter (`backend/app/services/portfolio_math.py`)**:
  - Updated `_build_sanitized_account_snapshots` (`anchor_today_val`) and `_reconstruct_account_balance` (`today_balance_override`) to use guarded `today` balances from `_guarded_today_account_balances` across `compute_net_worth_timeseries`, `compute_net_worth_history`, and `compute_net_worth_date_breakdown`.
  - Expanded the backward cliff filter (keeping `manual_verified` anchors untouched) to strip 60-day cliffs (`<= 60d`, `>= $50k`, `<45%` or `>250%`) and 365-day partial-account outliers (`<= 365d`, `>= $100k`, `<20%` or `>500%`, `partial_account_outlier`).
  - Ensured `compute_net_worth_date_breakdown` uses `eff_acc_today` for `today_shares`, `today_balance_minor`, and `delta_vs_today_minor`.
- **Tests (`backend/tests/test_v2231_my529_statement_holdings.py`, `tests/invariants/test_v222_platform_invariants.py`)**: Added backend and cross-surface invariant coverage.

## [2.23.1] - 2026-11-29

### Fixed
- **`my529` Quarterly Statement Holdings Extraction, `SecurityQuote` Duplicate-Key Fix & Net Worth Historical Partial-Account Cliff Filter (`backend/app/services/market_data.py`, `backend/app/services/portfolio_math.py`, `backend/app/services/pdf_parser.py`, `backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`)**:
  - Added in-memory `quotes_by_sec_id` cache in `refresh_portfolio_quotes` so multiple accounts holding the same `Security` never trigger `UNIQUE constraint failed: security_quotes.security_id`.
  - Added Backward Cliff Filter in `_build_sanitized_account_snapshots` for non-liability `investment`/`retirement` accounts (`current_balance_minor >= 5_000_000`), stripping consecutive partial/corrupted snapshots within `<= 45` days (`>= $50k` and `<45%` or `>250%` of anchor, preserving `manual_verified` anchors) across `/history`, `/timeseries`, and `/breakdown`.
  - Added `extract_my529_statement_holdings` (ticker-less `my529` investment options & underlying funds from PDF tables/text + `MY529-PLAN`/`MY529-ED{YYYY}` ending-balance fallback) and wired it into `document_pipeline.py` and `scan_statement_bytes`.
- **Tests (`backend/tests/test_v2231_my529_statement_holdings.py`, `tests/invariants/test_v222_platform_invariants.py`)**: Added backend and cross-surface invariant coverage.

## [2.23.0] - 2026-11-29

### Added
- **Hardened `.xlsx` Upload Support Across Documents, Watch Folder, Imports, Statements & Portfolio (`backend/app/services/xlsx_parser.py`, `backend/app/services/rag_service.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/inbox_service.py`, `backend/app/services/import_service.py`, `backend/app/services/statement_scanner.py`, `frontend/src/lib/csv.ts`, `frontend/src/features/documents/DocumentsPage.tsx`, `frontend/src/features/accounts/WatchFolderInbox.tsx`, `frontend/src/features/connections/QuickAddModal.tsx`, `frontend/src/features/portfolio/PortfolioPage.tsx`)**:
  - Added stdlib-only `xlsx_parser.py` (`zipfile`, `xml.etree.ElementTree`, `csv`) with `validate_xlsx_bytes` (`10 MB` cap `413`, `PK\x03\x04` magic check, `50 MB` uncompressed zip-bomb cap, XXE `<!DOCTYPE`/`<!ENTITY` rejection `422`), `parse_xlsx_sheets` (sharedStrings, inlineStr, booleans, Excel serial date -> `YYYY-MM-DD`), `xlsx_to_csv_bytes`, and `extract_xlsx_text`.
  - Wired `.xlsx` extraction and CSV conversion into RAG/document uploads, Watch Folder inbox scanning, guided CSV/XLSX import preview/commit, statement scanner, and portfolio holdings/transaction ingestion.
  - Updated frontend file validation (`ALLOWED_EXTENSIONS`, `ALLOWED_STATEMENT_EXTENSIONS`) and dropzone `accept` attributes/labels across `DocumentsPage`, `WatchFolderInbox`, `QuickAddModal`, and `PortfolioPage`.
- **Tests (`backend/tests/test_v223_xlsx_uploads.py`, `frontend/src/features/documents/__tests__/DocumentsPage.test.tsx`)**: Added backend and Vitest coverage for `.xlsx` parsing, security validation, document upload, guided import, watch folder scan, and dropzone acceptance.

## [2.22.1] - 2026-11-29

### Fixed
- **Net Worth Stability Circuit Breaker, Non-Destructive Quote Delta & 1-Click Anomaly Resolution (`backend/app/services/market_data.py`, `backend/app/services/portfolio_math.py`, `backend/app/routers/net_worth.py`, `backend/app/services/pending_actions_service.py`, `frontend/src/features/overview/OverviewPage.tsx`)**:
  - Updated `refresh_portfolio_quotes` to apply pure market-price deltas (`new_mv - old_mv`) when `acc.current_balance_minor > 0` instead of overwriting balances with a partial quoted subset.
  - Added unified `_guarded_today_account_balances` circuit breaker across `compute_net_worth_summary`, `compute_realtime_net_worth`, `compute_net_worth_timeseries`, and `compute_net_worth_history` to hold prior verified balances on unexplained `>= 15%` (`> $10k`) asset drops or `>= 50%` (`> $10k`) liability spikes.
  - Added `POST /api/v1/net-worth/anomalies/{account_id}/resolve` (`restore_prior` | `accept_reported` with `manual_verified` snapshot + `AuditLog`), automatic `nw-anomaly-{account_id}` high-priority checklist Action Items, and upgraded the Overview Alarm Bell banner with 1-click **Restore Prior Balance** and **Confirm Change Is Real** actions.
- **Tests (`backend/tests/test_v2221_nw_circuit_breaker.py`, `tests/invariants/test_v222_platform_invariants.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend, invariant, and Vitest coverage.

## [2.22.0] - 2026-11-29

### Added
- **Multi-Bureau Credit Rating & Tradeline Linking (`backend/app/services/credit_service.py`, `backend/app/routers/credit.py`, `frontend/src/features/credit/CreditPage.tsx`)**:
  - Added `CreditScoreRecord` (`experian`, `equifax`, `transunion`) and `CreditReportAccount` models with idempotent migrations, `GET /api/v1/credit/summary`, `POST /api/v1/credit/scores`, `POST /api/v1/credit/accounts`, 1-click `link`, 1-click `create-account` (emitting `vault_updated` SSE), and `DELETE` soft-dismissal, plus auto-match suggestions.
  - Added `/credit` page with 3-bureau score cards, Log Bureau Score & Add Credit Report Account forms, `SensitiveValue` privacy masking, and 1-click Link / Setup New Account actions.
- **HNW Advisor Overhaul (`backend/app/services/projection_service.py`, `backend/app/services/advisor_service.py`, `frontend/src/features/advisor/AdvisorPage.tsx`)**:
  - Extended `_FED_SCF_BRACKETS` with `p99_5_minor` (`Top 0.5%`), `p99_9_minor` (`Top 0.1%`), and `p99_99_minor` (`Top 0.01%`), `hnw_tier`, and `gap_to_next_tier_minor`.
  - Added `hnw_positioning` 7-rung ladder, HNW-specific recommendations (Single-Stock Concentration, DAF Appreciated Stock Gifting, Umbrella Coverage, Estate/Revocable Trust, 529 Superfunding), and 5 interactive `learning_modules` rendered in `AdvisorPage`.
- **Per-Profile Financial To-Do / Checklist (`backend/app/services/pending_actions_service.py`, `backend/app/routers/advisor.py`, `frontend/src/features/checklist/ChecklistPage.tsx`)**:
  - Added `ChecklistTaskState` and `CustomChecklistTask` models, `GET /api/v1/checklist`, `POST /api/v1/checklist/{task_key}/status`, and `POST /api/v1/checklist/custom`.
  - Added `/checklist` page and top-bar pending count badge with member selector tabs, progress bars, `Verify`/`Provide Input`/`Make Decision` pills, inline note/decision input, Mark Done/Snooze, and Add Custom To-Do form.
- **Tests (`backend/tests/test_v222_credit_hnw_checklist.py`, `tests/invariants/test_v222_platform_invariants.py`, `frontend/src/features/credit/CreditPage.test.tsx`, `AdvisorPage.test.tsx`, `ChecklistPage.test.tsx`)**: Added backend, invariant, and Vitest coverage.

## [2.21.0] - 2026-11-29

### Added
- **Realtime Portfolio Net Worth & Crash Guardrail (`backend/app/db/models.py`, `backend/app/db/migrate.py`, `backend/app/services/market_data.py`, `backend/app/services/portfolio_math.py`, `backend/app/routers/net_worth.py`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/features/accounts/AccountsPage.tsx`)**:
  - Persisted `previous_close_decimal` on `SecurityQuote` (`yfinance` `fast_info.previousClose`) and synced `acc.current_balance_minor` when live holdings sum `> 0`.
  - Added `compute_realtime_net_worth` (`GET /api/v1/net-worth/realtime`, `POST /api/v1/net-worth/refresh-live`) classifying accounts into `live_holdings` (with intraday `day_change_minor` / `day_change_bps`), `constant_untracked` (`"Holdings unknown — assumed constant"` with non-zero snapshot fallback), and `cash_or_liability`.
  - Added `_effective_account_balance_minor` crash guardrail and `_detect_crash_anomalies` (`> 25%` and `> $10k` unexplained drop) across `compute_net_worth_summary` and `compute_net_worth_timeseries`.
  - Added Overview live Net Worth intraday badge, 60s auto-refresh toggle, manual **Refresh Live** button, **Constant-Value / Unknown Portfolios** pill, crash anomaly banner, and `Live Priced` / `Constant Value (Holdings Unknown)` badges on `AccountsPage`.
- **Forecast & Goals (`my529` + Age-Aware Per-Partner Mega Backdoor Roth) (`backend/app/services/planning_service.py`, `frontend/src/features/forecast/AnnualGoalsTab.tsx`)**:
  - Aggregated `total_529` across `ytd_529_minor`, YTD 529 funding transactions, bank-to-529 transfers (`match_investment_account_from_tx` deduped), and `PortfolioStatement` fallback.
  - Added age-aware 2026 IRS limits (`_irs_401k_limits_for_age`: `<50`, `50-59`/`64+`, `60-63` SECURE 2.0 Super Catch-Up) and per-participant 415(c) Mega Backdoor headroom with `member_breakdown` rendered in `AnnualGoalsTab`.
- **Tests (`backend/tests/test_v221_realtime_nw_and_goals.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend and Vitest coverage for realtime Net Worth, crash guardrails, `my529` YTD transfers, and age-aware per-partner Mega Backdoor Roth limits.

## [2.20.0] - 2026-11-29

### Added
- **One-Click `my529` / Plaid Error Fix & Non-OAuth 2FA Guardrails (`backend/app/services/plaid_service.py`, `backend/app/services/connectors.py`, `backend/app/routers/connections.py`, `frontend/src/features/accounts/AccountsPage.tsx`)**:
  - Normalized `ITEM_LOGIN_REQUIRED`, `login details`, `update mode`, and `mfa` errors to always set `status = "needs_reauth"` so Plaid Update Mode is never hidden behind generic `error`.
  - Added `NON_OAUTH_2FA_INSTITUTIONS = frozenset({"my529"})` cooldown guardrail (`is_batch_sync=True` / `?batch=true`) skipping `my529` / `utah educational` / `uesp` connections in `needs_reauth`/`error` or synced within 7 days (`status = "skipped_cooldown"`).
  - Added `POST /api/v1/connections/{connection_id}/switch-to-statement` (`switch_connection_to_statement`) converting connections to `csv_upload` + `healthy` while preserving all linked accounts, balances, holdings, and historical transactions.
  - Updated `AccountsPage` to render both **Fix via Plaid Update Mode** and **Switch to Statement Mode** (`switch-statement-${conn.id}`) on `my529` / Plaid `error` & `needs_reauth` connections, and updated **Sync All** to skip `needs_reauth`, `error`, and `my529` connections while passing `?batch=true`.
- **Tests (`backend/tests/test_v220_my529_recovery_guardrail.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend and Vitest coverage for `switch-to-statement`, `batch=true` cooldown skipping, and `needs_reauth` normalization.

## [2.19.3] - 2026-11-29

### Fixed
- **Accurate Unallocated Cash Across Employee-Funded Investments (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`, `frontend/src/features/cashflow/CashflowModeler.tsx`)**:
  - Updated `_compute_response` to subtract all employee-funded allocations (`payroll_rsu`, `payroll_aftertax`, `post_tax_surplus`, plus `max(0, payroll_pretax_alloc - total_pretax_ded)`) from `savings_typical` (`Net Take-Home = Expenses + Employee Invested + Unallocated Cash`), while keeping `employer_match` additive in `→ Invested`.
  - Updated `_build_plan_cashflow_summary` to source `Unallocated Cash` directly from `monthly_unallocated_cash_minor` so `Plan` Sankey matches the Cashflow Model KPI card identically.
  - Updated `CashflowModeler` to compute `unallocatedCashMinor = projectedSavingsMinor - employeeFundedAllocatedMinor` (excluding `employer_match`), updated the allocation bar and waterfall `SensitiveValue` `testId`s, and added unit tests in `backend/tests/test_v219_model_sankey_bridge.py` and `frontend/src/features/cashflow/__tests__/CashflowModeler.test.tsx`.

## [2.19.2] - 2026-11-29

### Fixed
- **Residual Non-RSU Tax Rate Derivation for Salary & Bonus (`backend/app/services/cashflow_service.py`)**:
  - Kept `eff_tax_bps` (`stub_tax_total / ytd_gross_minor`, clamped `0..6000`) for `tax_summary` and `rsu_tax_bps` (`(1 - ytd_rsu_offset_minor / ytd_rsu_minor) * 10000`, clamped `0..6000`) for `rsu_income`.
  - When `ytd_rsu_minor > 0`, `ytd_rsu_offset_minor > 0`, and `ytd_gross_minor > ytd_rsu_minor`, derived `cash_comp_tax_bps` from residual non-RSU tax `(stub_tax_total - (ytd_rsu_minor - ytd_rsu_offset_minor)) / (ytd_gross_minor - ytd_rsu_minor)` (clamped `0..6000`) and assigned it as `effective_tax_bps` on `salary` and `bonus` `income_items`.
- **Tests (`backend/tests/test_v218_ukg_ytd_summary_funding.py`)**: Verified `salary` and `bonus` receive `cash_comp_tax_bps`, `rsu_income` keeps `rsu_tax_bps`, `tax_summary` keeps `eff_tax_bps`, and `non_rsu_tax + rsu_tax == stub_tax_total`.

## [2.19.1] - 2026-11-29

### Fixed
- **Unified Cash Pool Sankey Topology & Tier 3 Paystub 401(k)/HSA Balancing (`backend/app/services/portfolio_math.py`, `backend/app/services/cashflow_service.py`)**:
  - Tracked `off_bank_payroll_minor` on Tier 3 `provenance == "paystub"` flows for `Paystub 401(k)` / `Paystub HSA` / `Paystub FSA` and balanced them into `Payroll Retirement & HSA` on the left when `total_dest_flows > max(0, income_minor - expense_minor)`.
  - Added Unified Cash Pool Topology when `tapped_total > 0`: `Total Income` (`hub-income`, Level 1) + `From Existing Savings` (`src-tapped-savings`, Level 1) -> `Total Cash Available` (`hub-cash-pool`, Level 2, `#0284C7`) -> `Total Expenses` (`out-expenses`, Level 3) & `Investments & Savings` (`out-savings`, Level 3) -> Level 4 buckets/accounts -> Level 5 leaf categories, with zero direct bypass links from `src-tapped-savings` to `out-expenses` or `out-savings`.
- **Tests (`backend/tests/test_v216_sankey_taxonomy_and_dedup.py`, `tests/invariants/test_v219_model_sankey_invariants.py`)**: Added pool conservation and zero-bypass edge assertions for deficit/tapped-savings months.

## [2.19.0] - 2026-11-29

### Added
- **Unified Cashflow Model <-> Cashflow Sankey Bridge (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`, `frontend/src/components/charts/CashflowSankey.tsx`, `frontend/src/types/api.ts`)**:
  - Implemented strict 3-Tier Per-Account Waterfall in `compute_final_destination_savings_flows`: Tier 1 (`provenance="transactions"`), Tier 2 (`provenance="model"` / `"model_ytd"`, using `CashflowModelRecord.investment_allocations_json` for 0-tx accounts with `off_bank_payroll_minor`, `off_bank_rsu_minor`, `source_document_id`, `source_document_title`, and `model_items`), and Tier 3 (`provenance="statement"` / `"paystub"`).
  - Updated `compute_cashflow_summary` to balance Tier 2 `off_bank_payroll_minor` (`Payroll Retirement & HSA`) and `off_bank_rsu_minor` (`RSU / Equity Vesting`) into `Total Income` without fabricating `From Existing Savings`, and updated `_build_plan_cashflow_summary` (`source="plan"`) to render account-linked `investment_allocations` under `Investments & Savings` with `model_items` and citations.
  - Added `SankeyModelItemSchema` + provenance fields on `SankeyNodeSchema`, 4-column Sankey Table view (`From | To | Source | Amount`) with provenance badges, tooltip provenance tags, and `SankeyModelInspector` drilldown drawer (`model_items`, `Overridden` pill, clickable source document citation, and `"Edit in Cashflow Model"`).
- **Tests (`backend/tests/test_v219_model_sankey_bridge.py`, `tests/invariants/test_v219_model_sankey_invariants.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend, cross-surface invariant, and Vitest tests for Tier 1 > Tier 2 precedence, off-bank payroll balancing, `source=plan` parity, provenance badges, and model/YTD drilldown.

## [2.18.1] - 2026-11-28

### Fixed
- **Chrome Print Preview Single-Cell UKG Table Extraction & Re-analyze (`backend/app/services/pdf_parser.py`, `backend/app/services/rag_service.py`)**:
  - Updated `_detect_table_section` to inspect full table body text when section headers sit outside bordered tables (ignoring `Premium OT` / `Qualified Tips`) and updated `_parse_ukg_tables` to parse single-cell wrapped Chrome Print Preview rows (`len(cells) == 1`) by stripping 4-decimal hours before `_MONEY_RE.findall` and normalizing wrapped hyphenated labels (e.g. `401K After-Tax`, `Goog Stock Unit`), plus summing `hours_decimal` across `earnings_items`.
  - Updated `reanalyze_documents` to upgrade `doc.category = "paystubs_w2"` whenever `detected == "paystubs_w2"` even if previously misclassified.
- **Cashflow Model 529 Investment Routing (`backend/app/services/cashflow_service.py`)**:
  - Allowed standalone `\b529\b` in non-tuition descriptions in `match_investment_account_from_tx` while keeping tuition under `"Education & 529"` as an expense, expanded `infer_monthly_investment_flows` via `_classify_portfolio_account_type` + `match_investment_account_from_tx`, and excluded 529/investment recurring outflows from `get_recurring_streams()["outflows"]` (routing to `investment_outflows`).
- **Tests (`backend/tests/test_v218_ukg_ytd_summary_funding.py`, `tests/invariants/test_v218_ukg_funding_invariants.py`)**: Added single-cell Chrome Print Preview UKG table tests and 529 recurring/bank outflow investment-routing invariant tests.

## [2.18.0] - 2026-11-28

### Added
- **Full UKG Print Preview YTD Pay Summary Extraction & Cross-Account Funding Engine (`backend/app/services/pdf_parser.py`, `backend/app/services/rag_service.py`, `backend/app/services/cashflow_service.py`, `frontend/src/features/cashflow/CashflowModeler.tsx`, `frontend/src/types/api.ts`)**:
  - Updated `_HOURS_RE` to 4 decimals (`\d{2,4}`), normalized Unicode hyphens/dashes in `_normalize_cell_label`, added borderless UKG Print Preview table detection (`Type | Hours | Amount`, `Type | Employee Amount | Employer Amount`, `Type | Amount`, ignoring Page 2 `Premium OT`/`Qualified Tips`), added Print Preview timestamp `pay_date` fallback, hours-based `periods_elapsed` (`pay_periods_per_year=26`), `is_full_year_summary` guard, `_parse_ukg_text_fallback`, and `paystubs_w2` classification keywords.
  - Updated `infer_monthly_investment_flows` and `get_ytd_paystub_model_breakdown` to use Net RSU (`ytd_rsu_offset_minor` / `Class C Offset`) for brokerage funding while keeping Gross RSU for income, include `Limited Purpose FSA`, compute `effective_tax_bps` + `tax_summary`, and auto-populate `target_account_id` + `target_account_name` from scoped accounts.
  - Rendered `-> {target_account_name}` badges on modeled contribution chips in `CashflowModeler`, extracted `parseTaxBps` / `formatTaxPctStr` for `Apply Modeled Values`, and verified `Re-analyze` button wiring on `DocumentsPage`.
- **Tests (`backend/tests/test_v218_ukg_ytd_summary_funding.py`, `tests/invariants/test_v218_ukg_funding_invariants.py`, `frontend/src/features/cashflow/__tests__/CashflowModeler.test.tsx`, `frontend/src/features/documents/__tests__/DocumentsPage.test.tsx`)**: Added 2-page synthetic UKG Print Preview PDF tests, cross-surface Net RSU & HSA ER Seed non-double-count invariant tests, and frontend `target_account_name` / `Re-analyze` tests.

## [2.17.2] - 2026-11-28

### Fixed
- **Cashflow Sankey & Investment Flow Accuracy (`backend/app/services/cashflow_service.py`)**:
  - Removed the over-broad `"529"` category-name shortcut in `match_investment_account_from_tx` so regular tuition/school/childcare outflows under `"Education & 529"` remain Expenses while explicit 529 descriptions (`my529`, `uesp`, `utah ed`, `utah 529`, etc.) route to 529 plans; guarded `"robinhood"` combined with `checking`/`savings`/`gold`/`cash`/`debit` from matching brokerage accounts.
  - Tightened `compute_final_destination_savings_flows` `inv_pos_txs` filtering with expanded `_non_contrib_kws` (`sweep`, `gold`, `margin`, `rebate`, `bonus`, `promo`, `cashback`, `settlement`, `option`, `proceeds`, `journal`, `fee`, `credit`, `adjustment`) and required `taxable_brokerage` inflows to match RSU vest or explicit funding keywords.
- **Cashflow Sankey Table View (`frontend/src/components/charts/CashflowSankey.tsx`)**: Updated Table view from 2 columns (`Flow | Amount`) to 3 columns (`From | To | Amount`) displaying both `sourceNode.name` and `targetNode.name` with `privacyMode` masking.
- **Tests (`backend/tests/test_v2132_rent_cashflow_visibility.py`, `backend/tests/test_v216_sankey_taxonomy_and_dedup.py`, `tests/invariants/test_cross_surface_cashflow_invariants.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend, cross-surface invariant, and Vitest coverage for `"Education & 529"` tuition expenses, brokerage sweep/promo exclusion, and 3-column Sankey Table view.

## [2.17.1] - 2026-11-28

### Fixed
- **YTD Model Suggestions Schema Alignment (`backend/app/services/cashflow_service.py`)**: Aligned `get_ytd_paystub_model_breakdown` with `YtdModelSuggestionsResponseSchema` by returning non-null `document_id` and `title` on `sources[*]`, `name`, `kind`, `cadence`, `ytd_total_minor`, and `basis_label` on `income_items[*]`, and `ytd_total_minor` / `basis_label` on `contribution_items[*]`.
- **Tests (`backend/tests/test_v217_doc_rename_and_ytd_modeling.py`)**: Added assertions for `document_id`, `title`, `name`, `ytd_total_minor`, and `basis_label`.

## [2.17.0] - 2026-11-28

### Added
- **Document Rename & Source-Document Citations (`backend/app/routers/documents.py`, `backend/app/services/rag_service.py`, `backend/app/db/models.py`, `backend/app/db/migrate.py`, `frontend/src/features/documents/DocumentsPage.tsx`, `frontend/src/stores/ui-store.ts`)**:
  - Added `PATCH /api/v1/documents/{doc_id}` (`update_document_metadata`) to rename uploaded documents and propagate `source_document_title` updates to linked `PaystubSnapshot` rows.
  - Added `source_document_id` and `source_document_title` columns on `PaystubSnapshot` (with idempotent `PRAGMA table_info` migration in `ensure_schema`), wired through `register_vault_document`, `reanalyze_documents`, and `route_uploaded_document`.
  - Added inline `Pencil` rename on `DocumentsPage` (`Save`/`Cancel`, `Enter`/`Escape`, invalidating `['documents']` & `['cashflow']`) and `focusDocumentId` cross-page citation navigation opening the cited document preview modal directly.
- **Monthly RSU/HSA/401(k)/Salary Modeling from Uploaded YTD Summaries (`backend/app/services/document_pipeline.py`, `backend/app/services/cashflow_service.py`, `backend/app/routers/cashflow.py`, `frontend/src/features/cashflow/CashflowModeler.tsx`, `frontend/src/types/api.ts`)**:
  - Added `ytd_employer_401k_match_minor`, `ytd_hsa_er_seed_minor`, and `gsu` aliases in `_extract_text_paystub_fields`, plus `get_ytd_paystub_model_breakdown` and `GET /api/v1/cashflow/ytd-model-suggestions?scope=...` computing monthly RSU, 401(k) Pre-Tax/After-Tax/Match, HSA, and Salary with exact source-document citations.
  - Preserved `source_document_id`, `source_document_title`, and `is_overridden` on `IncomeStreamIn` / `InvestmentAllocationIn` and added the `"Modeled from Uploaded YTD Summary"` card on `CashflowModeler` with `Apply Modeled Values` (preserving `is_overridden` rows), clickable citations, `Overridden` badges, and `Reset`.
- **Tests (`backend/tests/test_v217_doc_rename_and_ytd_modeling.py`, `frontend/src/features/documents/__tests__/DocumentsPage.test.tsx`, `frontend/src/features/cashflow/__tests__/CashflowModeler.test.tsx`)**: Added backend tests for `PATCH` rename + propagation, YTD monthly math + citations, and `is_overridden` persistence, plus frontend tests for inline rename, YTD modeling, citation navigation, and overrides.

### Changed
- **4-Level Non-Equal Cashflow Sankey Taxonomy (`backend/app/services/portfolio_math.py`, `frontend/src/components/charts/CashflowSankey.tsx`)**:
  - Updated `compute_cashflow_summary` to separate `Total Income` (`hub-income`, Level 1, exact `income_minor`) and `Total Expenses` (`out-expenses`, Level 2, exact `expense_minor`) alongside `Investments & Savings` (`out-savings`, Level 2), with macro expense buckets + `dest_flows` / `Unallocated Cash` at Level 3 and leaf expense subcategories at Level 4.
  - Added `From Existing Savings` (`src-tapped-savings`, Level 0) in deficit months (`expense_minor > income_minor`) or when verified `dest_flows > surplus_minor`, preserving exact flow conservation (`Total Inputs == Total Outputs`) without inflating `Total Income`.
  - Updated `CashflowSankey.tsx` (`drillableIds`, `viewMode === 'all'`, ancestor-preserving drill-down) for 4-level expansion (`Total Expenses` -> macro buckets -> leaf categories).
- **Tests (`backend/tests/test_v216_sankey_taxonomy_and_dedup.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added tests for multi-hop depository dedup (`$2k` not `$4k`), 10-day settlement lag dedup, quarterly `my529` statement non-override, surplus/deficit Sankey conservation, and 4-level frontend drill-down.

### Fixed
- **Double-Counting in `Investments & Savings` (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`)**:
  - Added unpaired depository inflow matching (`dep_pos_inflows`, `±7` days) in `compute_final_destination_savings_flows` so multi-hop depository transfers (`Checking -> Robinhood Savings -> Robinhood Brokerage`) only count on the final leg, widened `inv_pos_keys` dedup from `±5` to `±10` days, and moved `PortfolioStatement` fallback after transactions (gated on `dest_totals[acc_id] == 0` and statement window within `[start, end)`).
  - Updated `_is_own_account_inflow_transfer` to treat non-RSU/non-dividend funding inflows on investment/retirement accounts and `"deposit from ..."` on depository accounts as `internal_transfer`.

## [2.15.0] - 2026-11-28

### Added
- **Unified Canonical Transaction Classifier (`backend/app/services/tx_classifier.py`)**:
  - Added `classify_transaction_role` (`equity_trade`, `internal_transfer`, `investment_contribution`, `external_income`, `expense_offset`, `external_expense`) and `build_classification_context`, wired consistently into `compute_cashflow_summary` (`portfolio_math.py`), `get_flex_budget` (`budget_service.py`), and `get_actuals_suggestion` (`cashflow_service.py`) so Sankey, Flex Budget, and Cashflow Modeler actuals agree exactly.
- **Proactive Cashflow Data Health Audit (`backend/app/services/portfolio_math.py`, `backend/app/routers/transactions.py`, `frontend/src/components/widgets/CashflowHealthBanner.tsx`, `frontend/src/features/cashflow/CashflowPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `compute_cashflow_audit` and `GET /api/v1/cashflow/audit` evaluating 6 checks (`MISSING_RECURRING_BILL`, `BALANCE_ONLY_ACCOUNTS`, `UNMATCHED_INTERNAL_TRANSFERS`, `UNCATEGORIZED_SPEND`, `PLAN_VS_ACTUALS_DRIFT`, `STALE_OR_REAUTH_CONNECTIONS`).
  - Added collapsible `CashflowHealthBanner` (`cashflow-health-healthy` / `cashflow-health-toggle`) below the `CashflowPage` header with severity pills, `SensitiveValue` amounts, and action navigation to Cashflow tabs, `/accounts`, and `/transactions`.
- **Tests (`backend/tests/test_v215_cashflow_guardrails_and_audit.py`, `tests/invariants/test_cross_surface_cashflow_invariants.py`, `frontend/src/components/widgets/__tests__/CashflowHealthBanner.test.tsx`)**: Added cross-surface math invariant tests, 6-check audit endpoint tests, and `CashflowHealthBanner` unit tests.

### Fixed
- **Cashflow Sankey Left-Side Sources (`backend/app/services/portfolio_math.py`)**: Removed the synthetic `"Cash Reserves / Prior Savings"` (`src-cash-reserves`) Level 0 node and link from `compute_cashflow_summary` so the left side only displays actual income buckets while preserving full `dest_flows` (`Robinhood Brokerage`, `my529`, etc.) under `Investments & Savings`.
- **Tests (`backend/tests/test_v2132_rent_cashflow_visibility.py`)**: Updated assertions to verify `"Cash Reserves / Prior Savings"` and `"src-cash-reserves"` are absent while full investment destinations render.

## [2.14.0] - 2026-11-28

### Added
- **Duplicate File Deduplication by SHA-256 Checksum & Filename (`backend/app/services/rag_service.py`, `backend/app/routers/documents.py`, `backend/app/services/inbox_service.py`, `frontend/src/features/documents/DocumentsPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `_find_duplicate_vault_document` checking visible `VaultDocument` rows by exact `sha256` (`"checksum"`) then case-insensitive `filename` (`"filename"`), returning `duplicate=True`, `duplicate_reason`, `skipped=True` before extraction/routing in `register_vault_document` (with `allow_new_version: bool = Form(default=False)` on `/documents/upload` and `/documents/upload-batch`).
  - Added in-batch `seen_hashes` / `seen_filenames` deduplication and `skipped_duplicates` in `register_vault_documents_batch`, plus `VaultDocument` checksum + filename checks in `scan_watch_folder` (`inbox_service.py`).
  - Updated `DocumentsPage` and Zod schemas (`VaultDocumentDTOSchema`, `BatchDocumentUploadResultSchema`, `BatchDocumentUploadResponseSchema`) to surface skipped duplicate counts and `Duplicate (checksum)` / `Duplicate (filename)` badges.
- **Tests (`backend/tests/test_v214_file_dedupe.py`)**: Added 5 synthetic tests covering checksum duplicates, renamed identical-byte duplicates, filename duplicates with `allow_new_version`, batch in-batch + DB duplicates, and watch-folder `scan_inbox` deduplication.

## [2.13.2] - 2026-11-28

### Fixed
- **Rent & Explicitly Categorized Expense Visibility in Cashflow Sankey (`backend/app/services/portfolio_math.py`, `backend/app/routers/transactions.py`, `backend/app/services/rules_service.py`, `backend/app/services/transfer_matcher.py`, `backend/app/db/migrate.py`)**:
  - Added `_has_explicit_expense_category(cat)` so rent/Check/Zelle/Venmo/ACH outflows explicitly categorized under an expense category (e.g. `Housing & Utilities`) always appear in their expense bucket instead of being hijacked to `External Payments`.
  - Auto-cleared `is_internal_transfer=False` and `is_excluded_from_cashflow=False` when assigning an `expense` or `income` category via `PATCH /api/v1/transactions/{id}` or `apply_rules` / `preview_rule`, guarded rent/lease/Bilt tokens out of `_LOAN_REJECT_TOKENS`, and added startup `unexclude_explicit_rent_and_housing_txns(conn)` in `ensure_schema`.
- **Plaid Update-Mode `account_id` Rotation Auto-Heal (`backend/app/services/plaid_service.py`)**: Added `mask_last4` and single-account fallback auto-healing in `/accounts/get` when Plaid rotates `account_id` during Update Mode, and widened `is_my529_conn` detection (`my529`, `utah educational`, `uesp`, `529`).
- **Consistent `my529` & Investment Transfer Visibility in Cashflow Sankey (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`)**:
  - Expanded 529 keywords (`utah ed`, `utah educ`, `utah educational`, `utah 529`, `uesp`, `my529`, `529`) and added `cat_name` matching in `match_investment_account_from_tx` so `Education & 529` categories route to 529 accounts even on generic descriptions.
  - Updated `compute_cashflow_summary` to emit all `dest_flows` under `Investments & Savings` without truncating at `net_cashflow_minor`, adding `Cash Reserves / Prior Savings` (`src-cash-reserves`) on the left when `expense_minor + savings_node_amount > income_minor`.
- **Tests (`backend/tests/test_v2132_rent_cashflow_visibility.py`)**: Added 3 synthetic test suites covering rent visibility, `BILT RENT AUTOPAY` exclusion from CC autopays, expense recategorization flag clearing, `unexclude_explicit_rent_and_housing_txns`, Plaid `account_id` rotation auto-heal, `Cash Reserves / Prior Savings` Sankey conservation, and `UTAH ED SAV` / `Education & 529` routing.

## [2.13.1] - 2026-11-28

### Fixed
- **Single-Condition Rule `match_combinator` Validation (`backend/app/routers/rules.py`, `frontend/src/features/transactions/TransactionsPage.tsx`)**: Made `match_combinator` nullable (`str | None = Field(default="AND")`) on `RuleCreateRequest` and `RulePreviewRequest` (defaulting `None` to `"AND"`), and updated `buildRuleConditionPayload` to send `'AND'` instead of `null` when no second filter is active.
- **Tests (`backend/tests/test_v213_account_and_combo_rules.py`)**: Verified `match_combinator: None` succeeds on `POST /api/v1/rules/preview` and `POST /api/v1/rules`.

## [2.13.0] - 2026-11-28

### Added
- **Account-Scoped & Multi-Field Combination Transaction Rules (`backend/app/db/models.py`, `backend/app/db/migrate.py`, `backend/app/services/rules_service.py`, `backend/app/routers/rules.py`, `frontend/src/features/transactions/TransactionsPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `account_id`, `match_field_2`, `match_operator_2`, `match_value_2`, `match_combinator` (`AND` / `OR`), and `amount_direction` (`inflow` / `outflow`) to `CategorizationRule` with idempotent `PRAGMA table_info` schema migration in `ensure_schema`.
  - Added `"any"` (merchant OR description) field matching, `account_id` ownership/visibility validation (`404`), `amount_direction` filtering, `AND`/`OR` 2nd condition combination, and ReDoS validation (`422`) on `match_value_2` across `create_rule`, `preview_rule`, and `apply_rules`.
  - Added Account Scope (`rule-account-select`), Direction (`rule-direction-select`), `'any'` field option, `+ Combine with 2nd filter (AND / OR)` 2nd condition row, unified `buildRuleConditionPayload()` wired to live preview + save, and saved-rule condition badges on `TransactionsPage`.
- **Tests (`backend/tests/test_v213_account_and_combo_rules.py`, `backend/tests/test_v2121_dedup_plaid_and_relink.py`, `frontend/src/features/transactions/__tests__/TransactionsPage.test.tsx`)**: Added backend tests for account-scoped, `"any"`, `AND`/`OR` combo, `amount_direction`, and `match_value_2` ReDoS rules, 5 synthetic deduplication tests, and frontend multi-condition + account-scoped rule tests.

### Fixed
- **Comprehensive Duplicate Transaction Cleanup (`backend/app/services/transfer_matcher.py`, `backend/app/db/migrate.py`)**:
  - Partitioned `acc_txs` in `deduplicate_transactions` into `plaid_rows` (`plaid:*`) and `other_rows` (including `csv:`/`stmt:` imports) so Case A (Plaid vs. non-Plaid ±3 days) and Case B (non-Plaid vs. non-Plaid) mark duplicates `status="removed"` and `is_excluded_from_cashflow=True` while preserving `notes`/`is_reviewed`.
  - Added Case C (Plaid vs. Plaid): Subcase C1 removes `pending` Plaid rows superseded by `posted` Plaid rows within ±3 days; Subcase C2 removes re-linked/multi-sync `posted` Plaid duplicates (`>= 60s` `created_at` gap) while preserving legitimate same-batch identical purchases.
  - Added idempotent `deduplicate_existing_transactions(conn)` inside `ensure_schema` for automatic cleanup on startup/vault unlock.

## [2.12.0] - 2026-11-28

### Added
- **Live Rule Dry-Run Preview & Single-Transaction `"Set up as rule"` Flow (`backend/app/services/rules_service.py`, `backend/app/routers/rules.py`, `frontend/src/features/transactions/TransactionsPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `preview_rule(...)` and `POST /api/v1/rules/preview` returning `matched_count`, `would_update_count`, `already_matching_count`, and up to 10 `sample_matches` (with `will_change=True` sorted first), validating `match_field`, `match_operator`, ReDoS-safe regex (`422`), and `assign_category_id` (`404`).
  - Added inline `Set up as rule` prompt banner (`tx-setup-rule-prompt-btn`) after single-transaction category edits plus a per-row `Create rule from transaction` button, debounced live dry-run preview (`rule-dry-run-summary` + sample matches), and **`Save & Apply to Y Transactions`** (`POST /api/v1/rules` + `POST /api/v1/rules/apply`) invalidating `['rules']`, `['transactions']`, `['cashflow']`, and `['budgets']`.
- **Auto-Apply Active Rules on Sync & Document Ingest (`backend/app/services/plaid_service.py`, `backend/app/services/document_pipeline.py`)**: Wired `apply_rules(db, ctx, dry_run=False)` at the end of `sync_plaid_connection` and after transaction ingestion in `route_uploaded_document`.
- **Tests (`backend/tests/test_v212_rules_preview_and_apply.py`, `frontend/src/features/transactions/__tests__/TransactionsPage.test.tsx`)**: Added backend tests for null-safe matching, `POST /api/v1/rules/preview`, `apply_rules` transfer propagation, and `422` ReDoS guard, plus frontend tests for the `Set up as rule` banner -> live dry-run preview -> `Save & Apply` flow.

### Fixed
- **Null-Safe Rule Matching, Accurate Dry-Run Counts, & Transfer Propagation (`backend/app/services/rules_service.py`)**: Made `_matches_rule` null-safe across `merchant_normalized` / `merchant_raw` / `description_raw`, treated `Internal Transfer` / `Transfer` / `Credit Card Payment` assignments as `mark_as_transfer=True`, and computed exact `updated_count` during both `dry_run=True` and `dry_run=False`.

## [2.11.1] - 2026-11-28

### Added
- **Transactions Category Filter & Home Cashflow `MonthPicker` (`frontend/src/features/transactions/TransactionsPage.tsx`, `frontend/src/features/overview/OverviewPage.tsx`)**:
  - Added `categoryFilter` (`tx-category-filter`) supporting specific categories (`category_id=...`) and `Uncategorized` (`category_ids=__uncategorized__`), plus a `Clear filters` button to reset `search`, `accountFilter`, and `categoryFilter`.
  - Added `cfMonth` state and `<MonthPicker testId="overview-cf-month-picker" />` to the Home page Cashflow widget header when `cfTimeframe !== 'plan'`.
- **Tests (`backend/tests/test_v2111_plaid_authority_and_pdf_fallback.py`, `backend/tests/test_v2112_category_consolidation.py`, `backend/tests/test_v2104_cc_autopay_internal_transfer.py`, `frontend/src/features/transactions/__tests__/TransactionsPage.test.tsx`, `frontend/src/test/security-and-math.test.tsx`)**: Added 5 synthetic backend tests for Plaid-first authority / PDF fallback / `purge_pdf_txns_covered_by_plaid`, category consolidation + `consolidate_similar_categories` tests, `AUTOMATIC PAYMENT - THANK YOU` + Robinhood depository `Debit` tests, and frontend tests for category filtering, `Clear filters`, and `gradientUnits="userSpaceOnUse"` on horizontal Sankey links.

### Fixed
- **Canonical Category Consolidation & Deduplication (`backend/app/services/category_normalizer.py`, `backend/app/db/migrate.py`, `backend/app/services/statement_scanner.py`, `backend/app/services/plaid_service.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/transfer_matcher.py`)**:
  - Added `CATEGORY_ALIAS_MAP` and `canonical_category_name` mapping overlapping Plaid/scanner/legacy category names into Fin's canonical `DEFAULT_CATEGORIES` (`Dining & Coffee`, `Housing & Utilities`, `Healthcare & HSA`, `Shopping`, `Transportation`, `Salary & Income`, `Interest & Dividends`, `Internal Transfer`, `Education & 529`, `Subscriptions`, `Groceries`).
  - Added idempotent `consolidate_similar_categories(conn)` in `ensure_schema` to merge duplicate/alias categories per household and re-point `transactions`, `categorization_rules`, and `category_budget_configs`.
- **Automatic Payment & Robinhood Depository Debit Reclassification (`backend/app/services/transfer_matcher.py`, `backend/app/db/migrate.py`)**: Normalized punctuation in `_is_credit_card_payment_text` (matching `AUTOMATIC PAYMENT - THANK YOU` on both signs of credit card accounts) and added `_is_robinhood_depository_debit_transfer` for `Debit` / `ACH Debit` transfers on Robinhood depository accounts (excluding `Debit Card Purchase`).
- **Horizontal Sankey Link Rendering (`frontend/src/components/charts/CashflowSankey.tsx`)**: Switched `<linearGradient>` from `objectBoundingBox` to `gradientUnits="userSpaceOnUse"` with explicit `(sNode.x1, link.y0) -> (tNode.x0, link.y1)` SVG coordinates so 0-height horizontal Sankey links (e.g., `Investments & Savings -> Robinhood`) render cleanly.
- **`my529` Repeated-Reauth Mitigation & Holdings Regex (`backend/app/services/plaid_service.py`, `frontend/src/features/accounts/AccountsPage.tsx`)**:
  - Skipped unsupported `/investments/transactions/get`, `/liabilities/get`, and `/transactions/recurring/get` calls for `my529` / `Utah Educational` connections and surfaced a clear non-OAuth 2FA `status_message` on `PlaidItemLoginRequired` while preserving existing balances.
  - Filtered `needs_reauth` connections out of `Sync All` on `AccountsPage` and updated `hasSyncedHoldings` regex to `/\(\d+\s+holdings\b/i` so `Synced via Plaid (N holdings, M inv txns)` never triggers a false `Grant Holdings` badge.
- **Plaid-First Authority for Balances & Transactions (`backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/plaid_service.py`, `backend/app/db/migrate.py`)**:
  - Added `is_plaid_linked_account(acc)` and strengthened `_can_update_live_balance_from_doc` to always return `False` for Plaid-linked accounts (even at `$0` balance), and blocked `BalanceSnapshot` writes for `>= date.today()` from PDFs on Plaid-linked accounts.
  - Added `get_plaid_tx_coverage_start(db, acc)` so PDF/document transactions with `posted_date >= plaid_tx_start` are skipped (`skipped_plaid_covered_txns`), while pre-Plaid historical rows or balance-only Plaid accounts (`0` Plaid txns) still fall back to PDF/CSV ingestion.
  - Added post-sync overlap cleanup in `sync_plaid_connection` and startup `purge_pdf_txns_covered_by_plaid(conn)` in `ensure_schema`.

## [2.11.0] - 2026-11-28

### Added
- **Dedicated Account-Level View on Portfolio Page (`frontend/src/features/portfolio/PortfolioAccountView.tsx`, `frontend/src/features/portfolio/PortfolioPage.tsx`)**:
  - Added `Overview` | `By Account` `SegmentedControl` in the Portfolio header bar and made rows in `Account Cost Basis & Value Breakdown` clickable (with keyboard support) to jump directly into Single Account Focus.
  - Implemented `PortfolioAccountView` with account-type filter pills (`All` + distinct `account_type`s), Grouped Cards Mode (market value, `% of portfolio`, cost basis or `—`, unrealized G/L or `—`, asset-class mix bar, inline holdings preview toggle, and `Inspect` button), and Single Account Focus Mode (`← All Accounts` back button, quick account switcher, 3 KPI cards with residual cash note, per-account `SemiCircleGauge` asset mix, account-scoped holdings table with clickable tickers, and clean balance-only state for 0-holding accounts).
- **Tests (`frontend/src/features/portfolio/__tests__/PortfolioAccountView.test.tsx`)**: Added 3 unit tests covering grouped cards + type filtering, Single Account Focus (KPIs, gauge, holdings table, ticker click, back navigation), and balance-only state.

## [2.10.3] - 2026-11-28

### Added
- **RSU & Investment Transaction Ingestion from CSV/PDF Uploads (`backend/app/services/document_pipeline.py`)**:
  - Added `_extract_investment_transactions` supporting CSV activity exports (e.g., Schwab EAC `Lapse` / `Stock Plan` with `qty * price` fallback) and PDF/text lines, skipping equity `buy`/`sell`/`reinvest` rows and balance/summary rows, and classifying `RSU / Equity Vesting`, `Dividends & Interest`, and `Investment Contribution` transactions idempotently into `Transaction`.
  - Updated `_extract_csv_holdings` to skip activity CSVs and allowed `bank_credit_statements` to match explicit `effective_link_id` investment/retirement accounts while skipping equity trades.
- **Tests (`backend/tests/test_v2103_rsu_doc_ingest_and_balance_guard.py`, `backend/tests/test_v2104_cc_autopay_internal_transfer.py`)**: Added synthetic tests covering Schwab EAC CSV RSU `Lapse` ingestion + `Sell` skipping + live Plaid balance protection, `$0` bank statement PDF protection, `commit_statement_preview` balance protection, credit-card autopay -> `Transfer` reclassification (excluding real loans like mortgages), and `PATCH` `Transfer` category auto-flagging.

### Fixed
- **Automatic Credit Card Autopay -> Internal Transfer Reclassification (`backend/app/services/transfer_matcher.py`, `backend/app/db/migrate.py`, `backend/app/routers/transactions.py`)**:
  - Added `_is_credit_card_payment_text(desc, credit_acc_names)` (excluding real loans like mortgages/auto/student/HELOC) and updated `match_internal_transfers` + startup `reclassify_credit_card_autopays(conn)` to mark CC autopay outflows/inflows as `is_internal_transfer=True`, `is_excluded_from_cashflow=True`, and category `Transfer`.
  - Updated `patch_transaction` so assigning a `Transfer` / `Internal Transfer` / `Credit Card Payment` category automatically sets `is_internal_transfer=True` and `is_excluded_from_cashflow=True` when omitted.
- **Live Account Balance Protection on Document Uploads (`backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`)**:
  - Added `_can_update_live_balance_from_doc(acc, new_balance_minor)` preventing document uploads from overwriting live Plaid-connected (`connection_id != None`) or positive balances with `<= 0` across `portfolio_statements`, `bank_credit_statements` (fixing the dead-code check), and `commit_statement_preview`.
  - Prevented creating `$0` `PortfolioStatement` / `BalanceSnapshot` rows when `end <= 0` and protected `manual`, `manual_verified`, `plaid`, and `sync` `BalanceSnapshot` rows from being overwritten.

## [2.10.2] - 2026-11-28

### Fixed
- **Remaining Historical Net Worth Dip Blind Spots (`backend/app/services/portfolio_math.py`, `backend/app/db/migrate.py`, `backend/app/routers/accounts.py`)**:
  - Restricted `manual` bypass in `_build_sanitized_account_snapshots` to `source == "manual_verified"` only (tagging `POST /accounts/{account_id}/snapshots` as `manual_verified`), closed the `prev_val is None` earliest-snapshot blind spot (`<= 35` days to `next_dt`, `< 0.35x` / `> 2.8x`), and closed the `acc.is_liability` V-spike blind spot (`> max(2.5x, +$50k)`).
  - Added series-level `_smooth_series_single_day_glitches` in `compute_net_worth_timeseries` and `compute_net_worth_history` before derived metrics, and strengthened `purge_anomalous_historical_snapshots` to purge pre-`v2.10.1` `source="manual"` `$0` historical snapshots and `$0` `portfolio_statements` while preserving `manual_verified`.
- **Owner-Aware Investment Matching & Cashflow/Sankey Routing (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`)**:
  - Added `_pick_best_inv_account` (owner-aware + token-scored + `"brokerage"` fallback) in `match_investment_account_from_tx` so transfers route to the matching owner's account (e.g. `my529`), and replaced `inv_captured` account-level lockout with per-transaction dedup in `compute_final_destination_savings_flows`.
  - Excluded paired `inv_ids` brokerage transfers from expenses in `compute_cashflow_summary`, and mapped outflows categorized under `group_type == "income"` to `Taxes & Withholding` or `Other Expenses` so `Income` never appears as an expense node.
- **Tests (`backend/tests/test_v2101_net_worth_dip_guardrails.py`, `backend/tests/test_v2102_cashflow_routing.py`, `tests/invariants/test_net_worth_dip_invariants.py`)**: Added regression and invariant tests covering all 5 dip blind spots and all 3 Cashflow/Sankey routing fixes.

## [2.10.1] - 2026-11-28

### Added
- **Plaid-Reported State Tagging & Growth/Inflow Attribution (`backend/app/services/plaid_service.py`, `backend/app/services/portfolio_math.py`)**: Tagged daily Plaid `BalanceSnapshot` rows with `source="plaid"`, and added `net_inflows_minor`, `organic_growth_minor` (`period_change_minor - net_inflows_minor`), and `plaid_snapshot_days` to `compute_net_worth_history`.
- **Tests (`backend/tests/test_v2101_net_worth_dip_guardrails.py`, `tests/invariants/test_net_worth_dip_invariants.py`)**: Added 8 regression and invariant tests covering `$0` `PortfolioStatement` filtering, V-dip (`<0.45x`) / V-spike (`>2.5x`) / `$0`-cliff rejection, statement summary-total exclusion, liability snapshot interpolation, cross-endpoint `net_worth_minor` consistency, Plaid `source="plaid"` + growth/inflow identity, and `purge_anomalous_historical_snapshots`.

### Fixed
- **Unified Historical Net Worth Snapshot Sanitization & V-Dip Guardrails (`backend/app/services/portfolio_math.py`)**:
  - Extracted `_build_sanitized_account_snapshots(acc, snaps, stmts, today)` enforcing strict source priority (`manual` > `plaid`/`sync` > `statement_pdf`/`statement` > `portfolio_statement` > `market_backfill`), filtering `$0` `PortfolioStatement`s, and rejecting `$0`-cliff, V-dip (`<0.45x`), and V-spike (`>2.5x`) historical outliers on non-`manual` asset snapshots across `compute_net_worth_timeseries`, `compute_net_worth_history`, and `compute_net_worth_date_breakdown`.
  - Fixed liability reverse-walk cliff in `_reconstruct_account_balance` by interpolating/carrying flat from snapshots when historical snapshots exist on `acc.is_liability`.
- **Statement Ingestion Guardrails & Startup Self-Heal (`backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/plaid_service.py`, `backend/app/db/migrate.py`)**:
  - Split `is_account_balance_row` vs. `is_summary_total_row` so flow totals (`Total Interest`, `Total Deposits`) never become `BalanceSnapshot` rows, tagged statement snapshots `source="statement"`, prevented overwriting `manual`/`plaid`/`sync` snapshots, skipped `<= 0` `PortfolioStatement` / `BalanceSnapshot` writes when `current_balance_minor > 0` (or `<= 0` on Plaid), and added `purge_anomalous_historical_snapshots(conn)` in `ensure_schema`.

## [2.10.0] - 2026-11-28

### Added
- **Schwab `/investments/transactions/get` Pagination & Zero-PII Diagnostics (`backend/app/services/plaid_service.py`)**:
  - Paginated `/investments/transactions/get` (`options={"count": 100, "offset": offset}`, up to 10 pages / 1000 rows), merging `securities` and aggregating YTD dividends across all pages.
  - Tracked `inv_txns_raw`, `inv_txns_saved`, `inv_trades_skipped`, `inv_other_skipped`, and `inv_txns_err` (flagging `investments_consent_needed = True` on `ADDITIONAL_CONSENT_REQUIRED` / `CONSENT`), surfaced `inv_txns_synced` / `inv_txns_raw` in the sync response and `conn.status_message`, and emitted a zero-PII `plaid.sync` structured log line.
- **Internal vs. External Account Money Network & Exact Double-Entry Ledger Reconciliation (`backend/app/services/portfolio_math.py`, `backend/app/routers/transactions.py`, `frontend/src/components/charts/LedgerNetworkView.tsx`, `frontend/src/features/cashflow/CashflowPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `compute_ledger_network` and `GET /api/v1/cashflow/ledger-network` returning `nodes`, `edges`, and `reconciliation` with exact 1-to-1 transaction partitioning (`internal_paired`, `internal_one_sided`, `external_inflow`, `external_outflow`), `equity_trades_excluded_count`, and per-account opening/closing/delta/variance reconciliation (`full` / `partial` / `balance_only`).
  - Added `LedgerNetworkView` (4-card Reconciliation Proof Bar, 5-column Interactive Account Network SVG, and Account Ledger Proof table with `All` / `Internal` / `External` / `Gaps / Balance-Only` filters) under the `Ledger Network` tab on `CashflowPage`.
- **Tests (`backend/tests/test_v210_ledger_network_and_schwab_diag.py`, `frontend/src/components/charts/__tests__/LedgerNetworkView.test.tsx`)**: Added backend and frontend tests for paginated `/investments/transactions/get`, `ADDITIONAL_CONSENT_REQUIRED` + zero-PII `plaid.sync` logging, `GET /api/v1/cashflow/ledger-network` double-entry reconciliation, and `LedgerNetworkView`.

## [2.9.3] - 2026-11-28

### Fixed
- **PDF Statement Balance-Row & Running-Balance Mis-Ingestion (`backend/app/services/statement_scanner.py`, `backend/app/services/document_pipeline.py`, `backend/app/services/plaid_service.py`)**:
  - Added `is_balance_or_summary_row(desc)` to filter `Beginning Balance`, `Ending Balance`, `Daily Balance`, `Total Deposits`, etc. out of `transactions` and upsert them as `BalanceSnapshot(source="statement")`.
  - Updated PDF table extraction and `_TX_LINE_RE` / `tx_re` to parse two-column `Amount + Running Balance` rows using the transaction amount (`group(3)` / `cells[-2]`) and ignore the trailing running balance.
- **Strict Equity-Trade vs. RSU-Vest Separation (`backend/app/services/portfolio_math.py`, `backend/app/services/cashflow_service.py`, `backend/app/services/plaid_service.py`)**:
  - Added `_is_equity_trade_text(text)` and tightened `_is_rsu_vest_text(text)` (removing bare `goog`/`googl` and `schwab`/`charles schwab`/`schwab moneylink`), blocking `buy`/`sell`/`dividend reinvestment` and equity-trade rows in `/investments/transactions/get`, `compute_cashflow_summary`, and `compute_final_destination_savings_flows`.
- **Self-Healing Startup & Sync Cleanup (`backend/app/db/migrate.py`, `backend/app/services/transfer_matcher.py`)**: Added idempotent `purge_balance_entry_transactions(conn)` (invoked on vault unlock in `ensure_schema` and in `deduplicate_transactions`) to remove legacy balance pseudo-transactions (preserving `BalanceSnapshot`), repair/dedup swallowed running-balance `Auto-fed from ...` rows, and remove legacy `plaid_inv:*` equity-trade rows.
- **Tests (`backend/tests/test_v293_balance_row_cleanup.py`, `backend/tests/test_v28_rsu_and_funding_flows.py`)**: Added tests for Robinhood two-column + balance-row PDF parsing, `purge_balance_entry_transactions` (including `Buy GOOGL`), and Robinhood `Buy GOOGL` vs. Schwab `Stock Plan Activity` separation.

## [2.9.2] - 2026-11-28

### Fixed
- **Share-Based Schwab RSU Vest Ingestion (`backend/app/services/plaid_service.py`)**: Built `inv_sec_by_id` from `/investments/transactions/get` `securities`, computed `inflow_minor = _to_minor(qty * px)` (falling back to `securities[].close_price`) when `amount == 0`, checked `_is_rsu_vest_text(f"{iname} {ticker}")`, and upgraded existing zero-amount/uncategorized RSU rows on re-sync.
- **Paystub RSU Fallback & Unpaired Own-Account Inflow Exclusion (`backend/app/services/portfolio_math.py`)**: Added `_is_own_account_inflow_transfer` to exclude unpaired own-account depository inflows from `income_minor` and `Other Income`, and added Paystub RSU fallback in `compute_cashflow_summary` when no RSU vest transaction exists in the window.
- **Tests (`backend/tests/test_v292_rsu_and_own_transfers.py`)**: Added unit tests for share-based `amount=0` Plaid RSU ingestion, Paystub RSU fallback, and unpaired own-account inflow exclusion.

### Changed
- **Transfer Matcher Window (`backend/app/services/transfer_matcher.py`)**: Widened default `max_days` on `match_internal_transfers` from `5` to `7`.

## [2.9.1] - 2026-11-28

### Fixed
- **Google GSU / Schwab Stock Plan / RS Lapse / MoneyLink RSU Attribution (`backend/app/services/portfolio_math.py`, `backend/app/services/cashflow_service.py`, `backend/app/services/plaid_service.py`)**:
  - Expanded `_is_rsu_vest_text` with GSU, RS Lapse, Stock Plan/Grant/Award, Restricted Stock, Journaled Shares, Share/Stock Deposit, Schwab MoneyLink/Charles Schwab/EAC substrings and `\b(goog|googl|gsu|rsu|lapse)\b` regex, and added `_is_schwab_or_equity_account(acc)` so non-dividend/non-transfer inflows on Schwab/equity-award accounts classify under `RSU / Equity Vesting` instead of `Other Income`.
  - Reused `_is_rsu_vest_text` in `compute_final_destination_savings_flows` and expanded `/investments/transactions/get` `is_inflow` to accept `itype == "transfer"`, `isub` in `("stock distribution", "transfer", "deposit", "contribution")`, and GSU/RSU/Stock Plan/Lapse/Journal keywords.
- **Tests (`backend/tests/test_v28_rsu_and_funding_flows.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added `test_schwab_stock_plan_gsu_rs_lapse_and_moneylink_classify_as_rsu` and `ErrorBoundary` `Reload app` chunk-load recovery test.
- **Stale-Chunk Auto-Reload Recovery (`frontend/src/App.tsx`, `frontend/src/components/ui/ErrorBoundary.tsx`)**: Added `isChunkLoadError`, `tryReloadOnceForStaleChunk` (15s `sessionStorage` guard), `lazyWithReload` across all 12 lazy page imports, `vite:preloadError` listener, and `Reload app` recovery button in `ErrorBoundary` for stale Vite dynamic-import chunks.

## [2.9.0] - 2026-11-28

### Added
- **Quarterly & Annual Spend Buckets (`backend/app/routers/budgets.py`, `backend/app/services/budget_service.py`, `frontend/src/types/api.ts`, `frontend/src/features/cashflow/CashflowPage.tsx`, `frontend/src/features/cashflow/CashflowModeler.tsx`)**:
  - Added `period` (`monthly` | `quarterly` | `annual`) to `GET /api/v1/budgets/flex` and `get_flex_budget`, scaling `expected_income_minor` and bucket/category targets by `1x` / `3x` / `12x` over the matching calendar window and returning `period`, `period_label`, and `utilization_bps`.
  - Added `Monthly` | `Quarterly` | `Annual` `SegmentedControl` to both `CashflowPage` (`Flex Budget` & `Category Bars`) and `CashflowModeler` (scaling hero KPIs and spend bucket subtotals while keeping persisted model data in monthly minor units).
- **Custom `DatePicker` & `MonthPicker` (`frontend/src/components/ui/DatePicker.tsx`)**:
  - Built zero-dependency, accessible `DatePicker` (month/year dropdowns, 7-column day grid, Today highlight, optional Clear, Escape/outside-click dismiss) and `MonthPicker` (year switcher, 4×3 month grid, `This month` button).
  - Replaced all 11 browser-native `type="date"` / `type="month"` inputs across `CashflowPage`, `OverviewPage`, `AccountsPage`, `PortfolioPage`, `DocumentsPage`, `TaxPage`, `CalendarPage`, `InsuranceEstateTab`, and `QuickAddModal`.
- **Tests (`backend/tests/test_v29_spend_buckets_periods.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend tests for `monthly`, `quarterly`, and `annual` Flex Budget periods, and frontend tests for `DatePicker`, `MonthPicker`, `FlexBudgetResponseSchema`, and `CashflowModeler` cadence scaling.

## [2.8.1] - 2026-11-28

### Fixed
- **Plaid `ITEM_LOGIN_REQUIRED` 409 Handling on Remap / Link Token / Exchange (`backend/app/services/plaid_service.py`)**: Wrapped `/accounts/get` in `remap_plaid_connection` (and `finalize_plaid_mappings`) plus `create_link_token` / `exchange_public_token` to catch `PlaidItemLoginRequired`, persist `conn.status = "needs_reauth"`, and return `409 ITEM_LOGIN_REQUIRED` instead of `500`.
- **Update Mode Catch Message (`frontend/src/features/accounts/PlaidConnectModal.tsx`)**: Distinguished Update Mode (`reauthConnectionId` set) from initial Link token exchange in `handleLaunchPlaidLink` error handling.
- **Tests (`backend/tests/test_v241_portfolio_account_types.py`)**: Added `test_remap_plaid_connection_returns_409_item_login_required_instead_of_500`.

## [2.8.0] - 2026-11-28

### Added
- **Google RSU / Schwab Cross-Check & Complete `my529` / `401k` / `IRA` Funding Attribution (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`)**:
  - Included 529 and HSA accounts in `inv_accounts` regardless of `account_class`, captured all positive contribution/vesting transactions on `inv_accounts` (including RSU vesting rows when `is_internal_transfer == True`), added subtype-aware matching (`roth`, `ira`, `401k`, `529`/`my529`/`uesp`, `hsa`, `schwab eac`), and returned `tx_ids` per destination account.
  - Added dedicated `RSU / Equity Vesting` (`#8B5CF6`) income bucket with `+-5 day` Schwab/brokerage vesting cross-check and surfaced `inv_accounts` RSU vesting rows into `Investments & Savings -> Charles Schwab`.
- **Zero-Flicker, Zoomable `CashflowSankey` (`frontend/src/components/charts/CashflowSankey.tsx`)**:
  - Added component subgraph zoom (`zoomedNodeId` + `zoomHistory`, double-click or `sankey-zoom-component` / `sankey-zoom-out`) and crisp SVG `viewBox` canvas zoom & pan (`0.75`–`2.5` + pointer-drag pan).
  - Extracted `buildSankeyGraph` with dynamic anti-overlap `svgHeight` (`Math.max(380, Math.min(760, maxPerCol * 54 + 64))`), `nodePadding(20)`, and strict `.nodeAlign` column alignment.
- **Tests (`backend/tests/test_v28_rsu_and_funding_flows.py`, `backend/tests/test_v27_account_flow_graph.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend and frontend tests for RSU vesting, `my529`/`401k`/`Roth IRA` funding attribution, strict `Account Flow` column/flow invariants, zero-flicker `h-9` status strip, and subgraph/canvas zoom.

### Fixed
- **Sankey Hover/Refetch Flicker (`frontend/src/components/charts/CashflowSankey.tsx`)**: Fixed-height (`h-9`) status/breadcrumb strip, stabilized `useEffect` reset deps (`[summary.month, summary.period_start, summary.period_end, summary.data_source]`), `pointerEvents="none"` on `<text>` labels, wider transparent hit-rects, and stable gradient IDs.
- **`Account Flow` Topology & Hairlines (`backend/app/services/portfolio_math.py`)**: Enforced strict levels (`0` Sources -> `1` Checking -> `2` Savings/Credit -> `3` Investments/529/HSA -> `4` Expenses/External Payments/Retained Cash), added `Prior Balance / Statement Float` (`af-src-prior-balance`) for spending shortfalls, consolidated `Retained Cash` (`af-ret-cash`) for depository hubs, and rolled `< 3%` per-account expense hairlines into `Other Expenses`.

## [2.7.1] - 2026-11-28

### Fixed
- **Pure Plaid Update Mode Token for `needs_reauth` (`backend/app/services/plaid_service.py`)**: Updated `create_link_token` to omit `additional_consented_products` and `/item/get` product probing when `conn.status == "needs_reauth"` and no explicit `products` are passed, emitting an `access_token`-only Update Mode token for strict-MFA institutions like `my529`.
- **Unclipped Connection Error Callouts, Always-Available Sync, & Post-Reauth Retry (`frontend/src/features/accounts/AccountsPage.tsx`, `frontend/src/features/accounts/PlaidConnectModal.tsx`)**:
  - Refactored connection cards to `flex-col gap-2.5` with full-width `whitespace-normal break-words` `status_message` callouts (removing `truncate`) and removed the `{!needsReauth && ...}` guard so `Sync now` is always available.
  - Added `whitespace-normal break-words leading-relaxed` to the modal `role="alert"` banner and updated `onSuccess` Update Mode sync to wait `2500ms`, retry once after `4000ms` if `status === 'needs_reauth'`, and show clear guidance if MFA lag persists.
- **Tests (`backend/tests/test_v241_portfolio_account_types.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added unit tests for pure Update Mode link tokens, unclipped `ITEM_LOGIN_REQUIRED` error rendering, and `Sync now` availability under `needs_reauth`.

## [2.7.0] - 2026-11-28

### Added
- **Automated Investment Flow Detection & E2E Account-to-Account Money Flow Graph (`backend/app/services/cashflow_service.py`, `backend/app/services/portfolio_math.py`, `frontend/src/components/charts/CashflowSankey.tsx`, `frontend/src/types/api.ts`)**:
  - Added `match_investment_account_from_tx` with depository-transfer guards and canonical institution aliases (`robinhood_brokerage`, `my529`, `healthequity`, `schwab`, `vanguard`, `fidelity`, etc.), wired into both `compute_final_destination_savings_flows` and `compute_cashflow_summary`.
  - Added `compute_account_flow_graph` returning strict-DAG `account_flow_nodes` and `account_flow_links` (with `flow_type` in `income` | `own_transfer` | `investment` | `external_payment` | `retained`, retained-balance nodes `af-ret-*`, and DFS cycle-breaking).
  - Added `Account Flow` toolbar mode on `CashflowSankey` with color legend (`account-flow-legend`), distinct `own_transfer` / `external_payment` / `investment` link styling, `flow_type` hover pill, and 1-click `Own Transfer` / `External` reclassification toggle in `SankeyTransactionInspector`.
- **Own-Account Transfer vs External Payment Differentiation (`backend/app/services/portfolio_math.py`)**: Excluded matched depository-to-investment outflows and paired own-account transfers from Cash Flow expenses while routing unmatched external P2P/wire/transfer outflows (`Zelle`, `Venmo`, `PayPal`, `Cash App`, `Wire`, `Bill Pay`, `Check`) to `External Payments` (`#EA580C`) inside Cash Flow expenses.
- **Tests (`backend/tests/test_v27_account_flow_graph.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added E2E multi-hop account flow + Zelle external payment backend tests and `Account Flow` mode frontend tests.

### Changed
- **Transfer Matcher Window (`backend/app/services/transfer_matcher.py`)**: Widened `match_internal_transfers` default `max_days` from `4` to `5` to catch weekend ACH settlement lags.

## [2.6.2] - 2026-11-28

### Fixed
- **Incomplete Portfolio Cost Basis & Unrealized Gain Inflation (`backend/app/services/portfolio_math.py`, `frontend/src/features/portfolio/PortfolioPage.tsx`, `frontend/src/types/api.ts`)**:
  - Guarded portfolio-wide `total_cost_basis_minor`, `unrealized_gain_minor`, and `unrealized_gain_bps` with `has_complete_cost_basis` (returning `None` unless every holding reports cost basis) so partial cost basis is never subtracted from full portfolio market value.
  - Added `account_summaries` (grouped per account with `has_complete_cost_basis`, `cost_basis_minor`, `unrealized_gain_minor`, `unrealized_gain_bps`, `weight_bps`, and `account_type`) and rendered the **Account Cost Basis & Value Breakdown** table (`portfolio-account-summaries`) on `PortfolioPage` while hiding top-level `Total Cost Basis` / `Unrealized Gain / Loss` KPIs when incomplete.
- **Tests (`backend/tests/test_v262_account_cost_basis.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added mixed-coverage and complete-coverage backend tests and frontend tests verifying incomplete cost basis hides top-level KPIs and displays per-account cost basis only where complete.

## [2.6.1] - 2026-11-28

### Fixed
- **Plaid Partial-MFA Secondary Endpoint `needs_reauth` Loop (`backend/app/services/plaid_service.py`)**: Kept `PlaidItemLoginRequired` fatal only when Step 1 (`/accounts/get`) fails or `accounts_updated == 0`; secondary endpoints (`/transactions/sync`, `/investments/holdings/get`, `/investments/transactions/get`, `/liabilities/get`, `/transactions/recurring/get`) now catch `PlaidItemLoginRequired` when `accounts_updated > 0`, preserving `conn.status = "healthy"`, saving balances, and setting `status_message = "Synced balances via Plaid (institution requires MFA for additional data)"`.
- **Plaid Update Mode Propagation & Status Check (`frontend/src/features/accounts/PlaidConnectModal.tsx`)**: Omitted `products` from `/api/v1/plaid/link-token` during Update Mode (`reauthConnectionId`), waited `1500ms` after `onSuccess` before calling `/sync`, and checked `syncRes.status === 'needs_reauth'` before claiming re-authentication success.
- **Tests (`backend/tests/test_v241_portfolio_account_types.py`)**: Added `test_my529_secondary_item_login_required_keeps_connection_healthy_when_balances_updated`.

## [2.6.0] - 2026-11-28

### Added
- **Net Worth Date Breakdown Inspector (`backend/app/services/portfolio_math.py`, `backend/app/routers/net_worth.py`, `frontend/src/components/charts/NetWorthChart.tsx`, `frontend/src/features/overview/OverviewPage.tsx`, `frontend/src/types/api.ts`)**:
  - Added `compute_net_worth_date_breakdown` and `GET /api/v1/net-worth/breakdown` returning per-account balances on `target_date`, `today_balance_minor`, `delta_vs_today_minor`, reconstruction `source`, `snapshot_id`, `statement_id`, and `custom_snapshot`.
  - Wired `onSelectPoint` into `NetWorthChart` (`AreaChart` `onClick` and Table row click) and added the **Net Worth Breakdown** inspector card on `OverviewPage` with 1-click snapshot/statement removal and query invalidation (`['net-worth']`, `['accounts']`).
- **Snapshot & Statement Deletion Endpoints (`backend/app/routers/accounts.py`, `backend/app/routers/portfolio.py`)**: Added `DELETE /api/v1/accounts/{account_id}/snapshots/{snapshot_id}` and `DELETE /api/v1/portfolio/statements/{statement_id}` with ownership checks and `AuditLog` entries.
- **Tests (`backend/tests/test_v26_nw_breakdown.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend and frontend tests covering partial-ticker `backfill_portfolio_history` preservation, Net Worth date breakdown + snapshot deletion healing, `NetWorthBreakdownResponseSchema`, and `NetWorthChart` `onSelectPoint`.

### Fixed
- **`market_backfill` Partial-Ticker Dips (`backend/app/services/market_data.py`)**: Updated `backfill_portfolio_history` to preserve unpriced/529/money-market holdings (`h.market_value_minor`) and `residual_cash_minor` instead of dropping to `$0` on partial-ticker fetches.
- **Balance-Only & `NO_INVESTMENT_ACCOUNTS` Plaid Holdings (`backend/app/services/plaid_service.py`, `frontend/src/features/accounts/AccountsPage.tsx`)**: Treated `NO_INVESTMENT_ACCOUNTS` as `investments_unsupported = True`, set `status_message = "Synced via Plaid (balance only — no holdings reported)"` when `/investments/holdings/get` returns `0` holdings, and required `!conn.last_synced_at` for the implicit `Grant Holdings` fallback on `AccountsPage`.

## [2.5.0] - 2026-11-28

### Added
- **Monarch-Style Interactive Cashflow Sankey & Inline Transaction Inspector (`backend/app/routers/transactions.py`, `backend/app/services/portfolio_math.py`, `frontend/src/components/charts/CashflowSankey.tsx`, `frontend/src/types/api.ts`, `frontend/src/features/overview/OverviewPage.tsx`)**:
  - Enriched `compute_cashflow_summary` and `_build_plan_cashflow_summary` with `period_start`, `period_end`, and per-node `pct_of_income_bps`, `category_ids`, `tx_ids`, and `account_id`.
  - Added `category_ids` (supporting `__uncategorized__`), `tx_ids`, and `include_transfers` query filters to `GET /api/v1/transactions`, and `is_internal_transfer` to `PATCH /api/v1/transactions/{id}`.
  - Added `Groups` | `All Categories` | `Table` view mode toggle, breadcrumb trail (`All Cash Flow › Group › Category` + `Reset`), hover pill (`Source → Target · $Amount (XX.X% of income)`), connected path highlighting, `$Amount (XX.X%)` node labels, and an inline `SankeyTransactionInspector` drawer with inline Category, `Exclude`, and `Transfer` edits that invalidate `['cashflow']`, `['transactions']`, and `['net-worth']`.
- **Tests (`backend/tests/test_v241_portfolio_account_types.py`, `backend/tests/test_v25_monarch_sankey.py`, `frontend/src/test/security-and-math.test.tsx`)**: Added backend and frontend test coverage for account-type & granular asset-type portfolio buckets, `my529` `PRODUCTS_NOT_SUPPORTED` handling, 1M Net Worth transfer-filtering regression, Monarch Sankey metadata/filters/live PATCH, `AllocationChart` & `SemiCircleGauge` hover readouts, `Grant Holdings` suppression, and `SankeyTransactionInspector`.

### Fixed
- **Early-Month Net Worth Transfer Double-Counting (`backend/app/services/portfolio_math.py`)**: Filtered `is_internal_transfer`, `is_excluded_from_cashflow`, `is_quarantined`, `plaid_inv:*`, internal/card-payment transfer keywords, and brokerage/investment funding transfers via `_build_inv_tokens` and `_is_non_nw_transfer_tx` in `compute_net_worth_timeseries` and `compute_net_worth_history`, preventing double-counted multi-million-dollar spikes in earlier-month Net Worth history.
- **Unsupported Plaid Holdings Re-auth Loop (`backend/app/services/plaid_service.py`, `frontend/src/features/accounts/AccountsPage.tsx`)**: Separated `investments_unsupported` (`PRODUCTS_NOT_SUPPORTED` / `NOT_SUPPORTED`) from `investments_consent_needed` (`ADDITIONAL_CONSENT_REQUIRED` / `CONSENT`), setting `status_message = "Synced via Plaid (holdings not supported by institution)"` for institutions like `my529` and suppressing `Grant Holdings` / `Re-auth` warning buttons when healthy and unsupported.
- **Donut & Semi-Circle Chart Hover Readout (`frontend/src/components/charts/AllocationChart.tsx`, `frontend/src/components/charts/SemiCircleGauge.tsx`)**: Removed overlapping Recharts `<Tooltip>` from `AllocationChart`, tracked `hoveredKey` across pie slices and legend buttons, rendered hovered category/value/percentage cleanly in the center readout, and added hover readout swapping on `SemiCircleGauge`.
- **Uncategorized Non-Payroll Deposit Classification (`backend/app/services/portfolio_math.py`)**: Refined `_income_bucket_label` so uncategorized non-payroll deposits route to `Other Income` rather than `Salary & Payroll`.

### Changed
- **Rich Portfolio Allocation by Account Type (`backend/app/services/portfolio_math.py`)**: Classified portfolio accounts in strict priority order into `Taxable Brokerage`, `Retirement`, `HSA`, `529 / Education`, and `Bank Accounts`, including HSA and 529 accounts in the balance-level fallback loop.
- **Granular Asset-Type Classification (`backend/app/services/portfolio_math.py`, `frontend/src/components/charts/AllocationChart.tsx`)**: Classified portfolio holdings in strict priority order into `US ETFs & Funds`, `US Stocks`, `Intl Stocks & ETFs`, `US Bonds & Treasuries`, `Cash & Money Market`, `Crypto`, and `Other`, with matching frontend `LABEL_MAP` labels.

## [2.4.0] - 2026-11-28

### Added & Fixed
- **Generalized Plaid Update Mode Product Support (`plaid_service.py`)**: Split `has_inv` vs `has_liab` in `create_link_token`, added pre-flight `/item/get` + `/institutions/get_by_id` product capability intersection, and added graceful `INVALID_FIELD` / `not supported` retry fallback stripping unsupported products from `additional_consented_products`.
- **`1D` Net Worth & Snapshot-Safe History (`portfolio_math.py`, `NetWorthChart.tsx`)**: Added `"1D"` (`Today`) and dense range grids in `compute_net_worth_history` (`wealth_start_dt` branch) & `compute_net_worth_timeseries`, prevented reverse-walking `Transaction` rows on `investment`/`retirement` accounts (interpolating snapshots or carrying flat instead of `$0` cliffs on `5Y`), and rendered crisp points on `NetWorthChart` when `chartData.length <= 7`.
- **Interactive Click-to-Drill-Down `<10%` Sankey & Final-Destination Savings Flows (`portfolio_math.py`, `cashflow_service.py`, `CashflowSankey.tsx`)**: Added dynamic Level 2 elevation keeping `Other Expenses` strictly `< 10%` of total spend (with zero Level 3 children), `compute_final_destination_savings_flows` (netting pass-through depository transfers to `$0` and attributing final-destination investment/savings flows + paystub streams), and interactive click-to-drill-down (`level <= 2` collapsed default, click to expand Level 3 children + `Reset` pill).
- **Verification**: `79/79` backend tests, `57/57` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [2.3.0] - 2026-11-28

### Added
- **Reverse Transaction Balance Reconstruction & `1D` Range (`net_worth.py`, `portfolio_math.py`, `OverviewPage.tsx`)**: Added `"1D"` (`Today`) range and dense range grids (`1D`, `1W`, `1M`, `3M`, `1Y`, `5Y`, `ALL`), walking backward from `today` / future snapshots using active `Transaction` rows (`_reconstruct_account_balance`) so checking/credit-card balances evolve dynamically across every timeframe.
- **Market History Backfill & Automatic Live Price Refresh (`market_data.py`, `portfolio.py`, `PortfolioPage.tsx`)**: Added `POST /api/v1/portfolio/backfill-history` writing `BalanceSnapshot(source="market_backfill")` without overwriting `manual` or `plaid` snapshots, wired **Backfill Market History** button on `PortfolioPage`, and replaced manual **Refresh Prices** with throttled 5-minute automatic live price refresh + live status indicator.
- **Connected Institutions Sync All & Proactive Grant Holdings (`AccountsPage.tsx`)**: Added **Sync All** button to sequentially sync all active connections and always displayed highlighted **Grant Holdings** Update Mode on Plaid brokerage connections lacking synced holdings.
- **Verification**: `76/76` backend tests, `55/55` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [2.2.0] - 2026-11-28

### Added
- **Plaid Liabilities, Recurring Streams & Investment Dividends (`models.py`, `plaid_service.py`, `accounts.py`, `cashflow_service.py`, `cashflow.py`, `events.py`, `advisor_service.py`)**: Added `AccountLiabilityDetail` and `PlaidRecurringStream` (auto-migrated via `ensure_schema`), tapped `/liabilities/get` (credit APRs, minimum payments, statement balances, due dates, overdue flags, mortgage/student interest & YTD interest paid), `/transactions/recurring/get` (inflow/outflow streams), and YTD investment dividends -> `PortfolioStatement.dividends_minor`, added `GET /api/v1/cashflow/recurring`, surfaced liability due dates & `>= $50` recurring bills in `/api/v1/events/upcoming`, and added overdue / `>= 18%` APR / mortgage YTD interest insights in `advisor_service.py`.
- **Liability Metadata & Plaid Recurring Bills UI (`AccountsPage.tsx`, `CashflowModeler.tsx`)**: Displayed APR %, Min Payment, Statement Balance, Due Date, YTD Interest Paid, and Overdue badge on Credit/Loan Account cards, and added the **Plaid Recurring Bills & Subscriptions** strip with 1-click `+ Add` inside `CashflowModeler`.
- **Verification**: `74/74` backend tests, `53/53` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [2.1.0] - 2026-11-28

### Added
- **Wealth Creation Start Date & Normalized Historical Net Worth (`models.py`, `net_worth.py`, `portfolio_math.py`, `OverviewPage.tsx`, `NetWorthChart.tsx`)**: Added `wealth_start_date` and `starting_net_worth_minor` to `ProjectionSettings` (`PUT /api/v1/net-worth/settings`), smooth pre-first-snapshot interpolation eliminating `$0 -> live` cliffs, `is_interpolated` / `growth_pct_bps` / `since_start_cagr_bps`, `Set Start Date` modal, and `$` / `%` normalized growth toggle.
- **Forward Net Worth Projections Overlay (`net_worth.py`, `portfolio_math.py`, `NetWorthChart.tsx`)**: Added `include_projection` & `projection_years` to `GET /api/v1/net-worth/history` returning `projected_points` via `simulate_forecast`, and wired the `+5Y Forecast` dashed violet overlay on `OverviewPage`.
- **Per-Account Historical States Viewer (`accounts.py`, `AccountsPage.tsx`)**: Added `GET /api/v1/accounts/{id}/snapshots` and the **Account Historical States** modal with growth % and inline `POST /api/v1/accounts/{id}/snapshots` logging.
- **Verification**: `73/73` backend tests, `52/52` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [2.0.1] - 2026-11-28

### Added
- **Plaid Investments / Holdings Consent & 1-Click Grant Holdings (`plaid_service.py`, `AccountsPage.tsx`, `PlaidConnectModal.tsx`)**: Added `optional_products: ["investments", "liabilities"]` on new Plaid Link tokens and `additional_consented_products: ["investments"]` in Update Mode for brokerage connections (zero extra Trial Item credits), prioritized `subtype` security asset class mapping (upgrading `"other"` securities), surfaced `holdings_synced` + `investments_consent_needed` with `"Synced balances — click Grant Holdings (Re-auth) to enable holdings"`, and wired 1-click **Grant Holdings** Update Mode + auto-sync + `['holdings']` invalidation.
- **Verification**: `71/71` backend tests, `51/51` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [2.0.0] - 2026-11-28

### Added & Fixed
- **Plaid Investment Sync & Portfolio Balance Fallback (`plaid_service.py`, `portfolio_math.py`)**: Wrapped `/transactions/sync` in `try/except ApiError` (re-raising `PlaidItemLoginRequired`) so investment-only Plaid Items still sync `/investments/holdings/get` and `/investments/transactions/get` (`plaid_inv:*` deduped transfer inflows), and added balance-level fallback (`CASH/FUND`, `quote_source="account_balance"`) in `compute_portfolio` for active investment/retirement accounts with `current_balance_minor > 0` and 0 `Holding` rows.
- **Bucket-Level Cashflow Sankey & Auto-Inferred Monthly Investment Flows (`portfolio_math.py`, `cashflow_service.py`, `CashflowModeler.tsx`)**: Replaced raw merchant strings in `compute_cashflow_summary` Sankey with 6 Macro Buckets -> top 4 Category buckets + `Other <Bucket>`, added `infer_monthly_investment_flows` (RSU -> Schwab, 401k -> Vanguard, HSA -> HealthEquity, 529 -> my529, Plaid investment flows & transfers) into `GET /api/v1/cashflow/actuals-suggestion` (`inferred_investment_flows`) and Sankey `Investments & Savings`, and added a 1-click **Apply Inferred Flows** strip in `CashflowModeler`.
- **Cross-Source Transaction Deduplication & Schwab `ins_11` Fix (`transfer_matcher.py`, `plaid_service.py`, `transactions.py`, `migrate.py`)**: Added `deduplicate_transactions` (Plaid vs. non-Plaid ±3d adoption + duplicate non-Plaid cleanup) + `POST /api/v1/transactions/deduplicate` + `match-transfers` hook, fixed `_PLAID_INS_ID_MAP` (`ins_11 -> schwab`, `ins_1 -> bofa`) prioritizing `institution_name` keywords, and added SQL self-heal in `ensure_schema`.
- **Verification**: `70/70` backend tests, `50/50` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.6] - 2026-11-28

### Added
- **Official Plaid PNG Logos & 30 Bundled 128×128 Institution PNGs (`models.py`, `plaid_service.py`, `frontend/public/logos/*.png`, `InstitutionBadge.tsx`)**: Added `logo_data_url` on `InstitutionConnection` and `Account` (auto-migrated via `ensure_schema`), best-effort `/institutions/get_by_id` logo fetch during Plaid exchange with strict PNG/JPEG magic-byte & `<= 256 KB` validation (rejecting SVG/HTML per `SEC-07`), DTO propagation across `/accounts`, `/connections`, and `/transactions` (`account_logo_data_url`), 30 locally bundled 128×128 PNG logos in `frontend/public/logos/*.png` (zero third-party hotlinking), and unified `InstitutionBadge` rendering across `AccountsPage`, `PlaidConnectModal`, and `TransactionsPage`.
- **Verification**: `65/65` backend tests, `49/49` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.5] - 2026-11-28

### Added & Fixed
- **Plaid Institution Normalization & Brand Badges + Account Type Icons (`plaid_service.py`, `InstitutionBadge.tsx`, `AccountsPage.tsx`, `PlaidConnectModal.tsx`, `TransactionsPage.tsx`)**: Added `normalize_institution_id` mapping Plaid `ins_*` IDs and names across 31 canonical institutions (with `"custom"` + `custom_institution_name` fallback), expanded `INSTITUTION_META` to 31 local bundled brand badges with word-boundary matching + deterministic palette initials for custom banks, exported `AccountTypeIcon` (`CreditCard`, `Landmark`, `TrendingUp`, `ShieldCheck`, `Home`), and wired `size="xs"` badges into Transactions.
- **Verification**: `64/64` backend tests, `48/48` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.4] - 2026-11-28

### Added & Fixed
- **Source Account Metadata, Filter & Export on Transactions (`transactions.py`, `TransactionsPage.tsx`, `csv.ts`, `OverviewPage.tsx`)**: Added `account_name`, `account_mask_last4`, and `institution_id` to `_tx_dto` (`GET /api/v1/transactions` & `PATCH /api/v1/transactions/{id}`), added an `Account` badge column, `Filter by account` dropdown, and `Account` CSV export column in `TransactionsPage`, and displayed source account + mask in `OverviewPage` `Recent Transactions`.
- **QuickAddModal Plaid Cleanup (`QuickAddModal.tsx`)**: Replaced `SimpleFIN / Live` and `Legacy CSV` tabs with **`Connect via Plaid`** (`Launch Plaid Connect` opening `PlaidConnectModal`), alongside `Statement PDF / CSV`, `Manual Account`, and `Balance Snapshot`.
- **Verification**: `63/63` backend tests, `47/47` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.3] - 2026-11-28

### Added & Fixed
- **Per-Profile Plaid Config & Trial Item Isolation (`models.py`, `migrate.py`, `plaid_service.py`, `PlaidConnectModal.tsx`)**: Scoped `PlaidConfigRecord` (`owner_user_id` + `uq_plaid_config_owner`) and `item_count` strictly per partner profile (`ctx.user_id`), added automatic legacy `plaid_configs` schema migration in `ensure_schema` with `ctx.household_id` AAD decrypt fallback, returned `owner_display_name`, and displayed `Plaid Account for {owner_display_name}` (`Profile-Scoped`) in `PlaidConnectModal`.
- **Page Title Polish (`frontend/index.html`)**: Updated `<title>` to `Fin - Personal Finance`.
- **Verification**: `62/62` backend tests, `46/46` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.2] - 2026-11-28

### Added
- **Guarded Permanent Delete for Archived Plaid Connections (`AccountsPage.tsx`)**: Added a 2-step **Delete Permanently** (`Confirm Delete` + `Cancel`) action on archived Plaid connections calling `DELETE /api/v1/connections/{id}?permanent=true` and invalidating `['connections']` and `['plaid', 'config']`.
- **Verification**: `make build-frontend` (`0` errors, 2,331 modules), `make test-frontend` (`46/46` passed), `60/60` backend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.1] - 2026-11-28

### Added & Fixed
- **Plaid Dual-Secret Vault, Sandbox Default & Non-Destructive Archive/Re-map (`plaid_service.py`, `plaid.py`, `connections.py`, `PlaidConnectModal.tsx`, `AccountsPage.tsx`)**: Stored independent `sandbox` and `production` secrets inside encrypted `PlaidConfigRecord` (`has_sandbox_secret` / `has_production_secret`, allowing env switching without re-entering saved secrets), defaulted `PlaidConnectModal` to `sandbox`, updated `DELETE /api/v1/connections/{id}` to archive Plaid connections (`status="archived"`, preserving `access_token` + `item_id` unless `?permanent=true`), and added `POST /api/v1/plaid/connections/{id}/remap` + **Restore & Re-map** UI.
- **Verification**: `60/60` backend tests, `45/45` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.9.0] - 2026-11-28

### Added
- **Plaid Link + Existing/New Account Reconciliation + Live Sync (`plaid_service.py`, `plaid.py`, `connectors.py`, `PlaidConnectModal.tsx`, `AccountsPage.tsx`)**: Added SQLCipher-encrypted `PlaidConfigRecord` (`sandbox` / `production` Trial Plan up to 10 items), `DefaultPlaidTransport` strictly pinned to `sandbox.plaid.com` & `production.plaid.com`, read-only product enforcement (`transactions`, `investments`, `liabilities`), `GET/PUT /api/v1/plaid/config`, `POST /api/v1/plaid/link-token` (with Update Mode re-auth), `POST /api/v1/plaid/exchange` (`mask_last4` + class auto-matching), `POST /api/v1/plaid/connections/{id}/finalize` (`link_existing` / `create_new` / `skip` + initial sync), incremental `sync_connection` delegation (`ITEM_LOGIN_REQUIRED` -> `needs_reauth`, inverted outflow signs, `Category` resolution, `Security`/`Holding` upsert), CSP `cdn.plaid.com` / `*.plaid.com` allowlist, and the 3-step `PlaidConnectModal` wizard.
- **Verification**: `60/60` backend tests, `44/44` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.8.0] - 2026-11-28

### Added & Fixed
- **1W Net Worth Range Fix (`net_worth.py`, `portfolio_math.py`)**: Added `"1W"` (`7` days) to `_VALID_RANGES` and `compute_net_worth_timeseries`, anchoring `start_date` with `current_balance_minor` fallback when fewer than 2 snapshot dates exist so `1W` always renders `>= 2` points (`200 OK`).
- **Alphanso-Style Net Cash Flow Funnel (`transactions.py`, `portfolio_math.py`, `CashflowSankey.tsx`, `OverviewPage.tsx`, `CashflowPage.tsx`)**: Added `source: "auto" | "actuals" | "plan"` to `GET /api/v1/cashflow/summary` with 4-level `CashflowModelRecord` funnel fallback (`_build_plan_cashflow_summary`) and `data_source` badge, upgraded `CashflowSankey` (`760×320` pastel gradient ribbons, 2-line `tabular-nums` labels, interactive hover tooltip), and added `1 month / 3 months / 6 months / 1 year / Monthly Plan` selector + expand-to-Sankey navigation.
- **Verification**: `59/59` backend tests, `43/43` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.7.0] - 2026-11-27

### Added
- **Brokerage Holdings Extraction & Portfolio Auto-Feed (`pdf_parser.py`, `rag_service.py`, `document_pipeline.py`, `DocumentsPage.tsx`)**: Broadened `extract_statement_fields` (`Total Account Value`, `Portfolio Balance`, `Current Value`, `period_end`) and `portfolio_statements` classification (`robinhood`, `etrade`, `morgan stanley`, `my529`, `healthequity`, `positions`, `cost basis`, `shares`, `etf`), added `_extract_csv_holdings` and `_extract_pdf_holdings` upserting `Security` + `Holding` rows idempotently (with chronological `as_of_date` guard), `PortfolioStatement`, `BalanceSnapshot`, and `current_balance_minor`, and displayed `· N holdings synced` on `DocumentsPage` while invalidating `['holdings']` and `['overview']`.
- **Verification**: `58/58` backend tests, `42/42` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.6.3] - 2026-11-27

### Added & Fixed
- **Linked Account Details Strip (`DocumentsPage.tsx`)**: When a statement document is already linked to an account (`linked_account_id` / `account_id`), `DocumentsPage` hides `Create & Link Account` and the `Link Account` dropdown and renders a `linked-account-{id}` strip showing the account name + `••last4`, `account_class` badge, `<SensitiveValue>` balance, synced transaction count, and a `Change` / `Cancel` toggle.
- **Verification**: `make build-frontend` (`0` errors, 2,330 modules), `make test-frontend` (`42/42` passed), `57/57` backend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.6.2] - 2026-11-27

### Added
- **1-Click Create & Link Account + Sibling Statement Auto-Sync (`document_pipeline.py`, `rag_service.py`, `documents.py`, `DocumentsPage.tsx`)**: Added `infer_account_from_document` (detecting `mask_last4`, `institution_id`, `account_class`, `account_type`, and friendly `name`), stored `suggested_account` on unlinked clarifications, added `POST /api/v1/documents/{doc_id}/create-and-link-account` (creating the `Account`, logging `account.create_from_document`, syncing the clicked statement and any sibling statements sharing `mask_last4`), and wired the 1-click `+ Create "<name>" & Link` button into `DocumentsPage`.
- **Verification**: `57/57` backend tests, `41/41` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.6.1] - 2026-11-27

### Fixed
- **Net Worth Hero Header Stability & Hover Deduplication (`OverviewPage.tsx`, `NetWorthChart.tsx`)**: Split the Net Worth Hero header into 3 fixed-height rows (`min-h-[44px]` `tabular-nums` hero figure, always-mounted Delta/CAGR badges toggled via `opacity-0 invisible pointer-events-none` on hover, and `tabular-nums` Assets/Liabilities sub-row) and deduplicated chart hover callbacks via `lastHoveredDateRef` so hovering causes `0px` vertical layout shift.
- **Verification**: `make build-frontend` (`0` errors, 2,330 modules), `make test-frontend` (`40/40` passed), `56/56` backend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.6.0] - 2026-11-27

### Added & Fixed
- **Credit Card CSV/PDF Ingestion, Sign Normalization & Real Categories (`document_pipeline.py`)**: Added CSV statement parsing via `_parse_csv_bytes` + optional `Category` extraction, raised per-statement cap from `200` to `1000` transactions, normalized credit-card purchase/payment signs (`_normalize_cc_amount`), resolved/created real `Category` rows (`category_id`), and idempotently repaired signs/categories on existing `Auto-fed from ` transactions during re-analyze.
- **Cashflow Actuals Suggestion & "Sync from Actuals" (`cashflow_service.py`, `cashflow.py`, `CashflowModeler.tsx`)**: Added `GET /api/v1/cashflow/actuals-suggestion?scope=...&months=6` computing monthly low/typical/high spending, category breakdown, and recurring bill candidates (excluding internal transfers), and wired a 1-click **From Your Actuals / Apply Actuals** strip + **+ Add detected recurring bills** pill into `CashflowModeler`.
- **Verification**: `56/56` backend tests, `40/40` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.5] - 2026-11-27

### Added & Fixed
- **Spreadsheet CSV Renderer & Clean Text Viewer (`DocumentPreviewModal.tsx`)**: Added RFC-4180 `parseCsvRows` helper and replaced raw `<iframe>` rendering for CSV and text files with a Fin-themed scrollable spreadsheet `<table>` (`N rows · M columns`, `Filter rows…` search, sticky `<thead>`, right-aligned `tabular-nums` numeric/currency cells, legacy chunk fallback) and styled `<pre>` text viewer while retaining `<iframe>` for PDFs.
- **Verification**: `make build-frontend` (`0` errors, 2,330 modules), `make test-frontend` (`39/39` passed), `55/55` backend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.4] - 2026-11-27

### Fixed
- **Same-Origin Framing Headers for Document Preview (`backend/app/main.py`)**: Updated `security_middleware` so `GET /api/v1/documents/*/content` returns `X-Frame-Options: SAMEORIGIN` and `Content-Security-Policy: default-src 'self'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; object-src 'self'; frame-ancestors 'self'`, enabling inline PDF/text iframe rendering in `DocumentPreviewModal` while keeping `X-Frame-Options: DENY` and `frame-ancestors 'none'` on all other routes (`SEC-07`).
- **Verification**: `55/55` backend tests, `37/37` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.3] - 2026-11-27

### Fixed
- **Cashflow Modeler W-2 Income Hydration & Cadence Persistence (`CashflowModeler.tsx`)**: Replaced `hydratedRef` with `hydratedScopeRef` so auto-save responses and background/SSE refetches never overwrite active user edits, updated `saveModel.onSuccess` to `setQueryData(['cashflow', 'model', scope], updatedData)` without broad `['cashflow']` invalidation, and persisted `amount_minor: gross` with `hydrateIncomeAmountMinor` per-cadence conversion + legacy `v1.5.0` recovery.
- **Verification**: `make build-frontend` (`0` errors), `make test-frontend` (`37/37` passed), `54/54` backend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.2] - 2026-11-27

### Fixed & Added
- **Spending Report Extractor & Auto-Matching (`statement_scanner.py`, `document_pipeline.py`)**: Expanded issuer keywords (`amex`, `bofa`, `wells fargo`, `citi`, `capital one`, `discover`, `apple card`, `bilt`, `sofi`, `ally`, `fidelity`, Chase card brands), upgraded `_match_owned_account` (`linked_account_id` -> `mask_last4` -> account name/institution -> single visible account), and added `_extract_spending_report` to route Spending Report / Year-End Summary PDFs directly into `CashflowModelRecord.everyday_expenses_json` with `0` false clarifications.
- **Inline Account Linker (`documents.py`, `rag_service.py`, `DocumentsPage.tsx`)**: Added `POST /api/v1/documents/{doc_id}/link-account` and inline **Link Account** + **Link & Sync** controls on statement/clarification document cards in `DocumentsPage`.
- **Removed 25-Page PDF Limit (`pdf_parser.py`)**: Removed `MAX_PDF_PAGES` (`25` pages) rejection in `validate_pdf_bytes`, `extract_pdf_text`, and `extract_pdf_layout_and_tables` while retaining `%PDF-` magic-byte and `10 MB` (`MAX_PDF_BYTES`) checks.
- **Verification**: `54/54` backend tests, `36/36` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.1] - 2026-11-27

### Fixed & Added
- **Flattened Document Preview & Error Transparency (`rag_service.py`, `DocumentPreviewModal.tsx`, `types/api.ts`)**: Returned top-level `id`, `title`, `category`, `document_date`, `version_number`, `filename`, `file_ext`, `byte_size`, `visibility`, `has_raw_file`, `mime_type`, `structured_summary`, `notes`, and `chunks` from `GET /api/v1/documents/{id}/preview` (alongside `document`), and surfaced real error messages + **Retry** button in `DocumentPreviewModal`.
- **Re-analyze & Incorporate Existing Vault Documents (`document_pipeline.py`, `rag_service.py`, `documents.py`, `DocumentsPage.tsx`)**: Added `POST /api/v1/documents/reanalyze` and `POST /api/v1/documents/{id}/reanalyze` with legacy `DocumentChunk` text reconstruction, W-2 & Google UKG text extraction, partner attribution, newer-tax-year W-2 Cashflow guard, `tax_returns` safe-harbor routing, idempotent `PortfolioStatement`/`BalanceSnapshot` upserts, and **Re-analyze & Sync All Documents** / **Analyze & Incorporate Now** UI.
- **Verification**: `53/53` backend tests, `36/36` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.5.0] - 2026-11-27

### Added
- **Cashflow v2 Waterfall, W-2 Tax Cut & Account-Linked Investment Allocations (`cashflow_service.py`, `projection_service.py`, `CashflowModeler.tsx`)**: Extended `CashflowModel` with `gross_monthly_minor`, `effective_tax_bps` (auto-computed from `compute_tax_estimate`), `pretax_deductions_monthly_minor`, `tax_monthly_minor`, `net_monthly_minor`, and `investment_allocations[]` (`target_account_id`, `source`), plus waterfall summary totals (`monthly_gross_income_minor`, `monthly_tax_minor`, `monthly_net_income_minor`, `monthly_allocated_investments_minor`, `monthly_unallocated_cash_minor`). Wired `investment_allocations[]` into `projection_service.py` so linked inflows compound directly inside each target account without double-counting.
- **Auto-Save & Deep-Link Expectation Focus (`CashflowModeler.tsx`, `PendingActionsCard.tsx`, `ui-store.ts`)**: Replaced manual Save with `700ms` debounced auto-save (`Saving…` / `✓ Saved`) invalidating `['pending-actions']` and `['forecast']`, added a top read-only **Cashflow Waterfall Strip**, and wired Pending Action clicks to scroll/focus/highlight the exact Cashflow Modeler section.
- **Verification**: `52/52` backend tests, `35/35` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks.

## [1.4.0] - 2026-11-27

### Added
- **One-Click Document Preview & Encrypted Raw Streaming (`models.py`, `documents.py`, `rag_service.py`, `DocumentPreviewModal.tsx`)**: Added `VaultDocument.raw_content` (`LargeBinary` inside SQLCipher) + `has_raw_file`, `GET /api/v1/documents/{id}/preview`, and `GET /api/v1/documents/{id}/content` (strictly `ViewerContext`-scoped `404` on cross-user `private` docs, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `frame-src 'self'` CSP). Wired `DocumentPreviewModal` (**Rendered | Extracted Text | Notes** + **Download**) into `DocumentsPage`, `VaultAskBar` RAG citations, and `InsuranceEstateTab`.
- **Top-Right Profile Avatar Sync (`auth.py`, `AppShell.tsx`, `HouseholdPage.tsx`)**: Included `avatar_data_url` and `avatar_color` in `/auth/me`, `/vault/unlock`, and `/vault/init`, passed them to the top-right `<MemberAvatar>`, and invalidated `['auth', 'me']` on profile save.
- **Verification**: `51/51` backend tests, `34/34` frontend tests, `68/68` root QA tests, `gitleaks` 0 leaks, and Security Sign-Off (`#384`).

## [1.3.1] - 2026-11-27

### Fixed
- **Non-HTTPS LAN `crypto.randomUUID` Fallback (`frontend/src/lib/id.ts`, `CashflowModeler.tsx`)**: Added `generateClientId()` using `crypto.randomUUID()` when available and falling back to `crypto.getRandomValues` RFC4122 v4 UUID on plain HTTP LAN origins (with `Date.now().toString(36)` final fallback), replacing all 3 `crypto.randomUUID()` calls in `CashflowModeler.tsx`.
- **Verification**: `make build-frontend` (`0` errors, 2,329 modules), `make test-frontend` (`33/33` passed), `gitleaks` 0 leaks.

## [1.3.0] - 2026-11-27

### Added
- **12-Month Financial & Tax Calendar (`planning_service.py`, `planning.py`, `CalendarPage.tsx`)**: Added `/calendar` with a 3×4 Jan–Dec grid, rolling IRS/FTB/FBAR/Open-Enrollment/Year-End events, `<= 365d` Forecast milestones, insurance renewals, category filters, and custom reminder CRUD (`GET /api/v1/calendar/annual`, `POST/DELETE /api/v1/calendar/events`).
- **Quantified Annual Goals (`ForecastPage.tsx`, `AnnualGoalsTab.tsx`)**: Added `GET /api/v1/goals/annual` and `POST/PATCH/DELETE /api/v1/goals/annual` tracking statutory 2026 limits (`401(k)`, `Mega Backdoor`, `HSA`, `IRA`, `529`) auto-fed from paystubs/accounts plus custom savings goals and inline `Log` contribution updates.
- **Insurance & Estate Readiness (`InsuranceEstateTab.tsx`, `planning.py`)**: Added `GET /api/v1/estate/readiness`, `POST/PATCH/DELETE /api/v1/estate/policies` (auto-flagging `renewing_soon` within 45 days), and 5-item Estate & Beneficiaries checklist (`PATCH /api/v1/estate/checklist/{item_key}`).
- **Wealth Strategies Explorer (`StrategiesPage.tsx`, `planning_service.py`)**: Added `/strategies` (`GET /api/v1/strategies`, `PATCH /api/v1/strategies/{id}`) evaluating 7 local deterministic playbooks (`Mega Backdoor Roth`, `Backdoor Roth`, `HSA CA Taxability`, `CA MFJ Safe-Harbor`, `Tax-Loss Harvesting`, `Idle Cash Optimization`, `529 Horizon`) with estimated impact and step-by-step checklists.
- **Verification**: `68/68` QA tests, `50/50` backend tests, `32/32` frontend tests, live Playwright E2E + 4 screenshots, `gitleaks` 0 leaks, and formal `DEC-024` Director approval.

## [1.2.1] - 2026-11-27

### Fixed
- **Seamless Tab & Scope-Switch Jitter (`App.tsx`, `AppShell.tsx`, `sse.ts`, charts)**: Added `placeholderData: keepPreviousData` and `staleTime: 30_000` on `QueryClient` while keeping `queryClient.clear()` strictly on vault lock/401 (`SEC-27`), converted 10 secondary routes to `React.lazy` with `min-h-[420px]` `Suspense` fallback and nav hover prefetch, wrapped `NetWorthChart`, `AllocationChart`, `CashflowSankey`, and `SemiCircleGauge` in `React.memo` (`isAnimationActive={false}`), and debounced SSE invalidations (`300ms`).
- **Verification**: `31/31` frontend tests, live Playwright instrumentation (`CLS = 0`, `0` blank flashes, `364.2 ms` scope switch), `gitleaks` 0 leaks, and formal `DEC-023` Director approval.

## [1.2.0] - 2026-11-27

### Added
- **Automagic Document -> Tax / Cashflow / Portfolio Auto-Feed (`document_pipeline.py`, `documents.py`, `DocumentsPage.tsx`)**: Uploading or batch-uploading documents automatically extracts structured data and feeds `paystubs_w2` -> `PaystubSnapshot` (Tax) + `CashflowModelRecord` W-2 income (Cashflow & Forecast), `portfolio_statements` -> `PortfolioStatement` + `BalanceSnapshot` (Portfolio & Overview), and `bank_credit_statements` -> deduplicated `Transaction`s + `BalanceSnapshot` (Transactions & Cashflow), emitting `vault_updated` SSE invalidations and displaying green `Auto-fed -> ...` pills in `DocumentsPage`.
- **Pending Actions & Household Expectation Validator (`pending_actions_service.py`, `advisor.py`, `PendingActionsCard.tsx`)**: Added `GET /api/v1/actions/pending` and `POST /api/v1/actions/pending/{id}/dismiss` combining scoped document clarifications with household completeness expectations (`expect_housing`, `expect_living`, `expect_childcare`, `expect_partner_income`, `expect_sporadic`), surfaced in `OverviewPage` Right Rail, `CashflowPage`, and `DocumentsPage`.
- **12-Month Rolling Financial & Tax Calendar (`events.py`)**: Expanded `GET /api/v1/events/upcoming` with rolling 365-day IRS/FTB quarterly taxes, Tax Filing + IRA/HSA + FBAR (`Apr 15` / `Oct 15`), Benefits Open Enrollment (`Nov 1`), Year-End Tax Review (`Dec 15`), and `<= 365d` Forecast milestones.
- **Verification**: `67/67` QA tests, `49/49` backend tests, `31/31` frontend tests, live Playwright E2E + 2 screenshots, `gitleaks` 0 leaks, and formal `DEC-022` Director approval.

## [1.1.0] - 2026-11-27

### Added
- **Batch Document Upload & Auto-Classification (`documents.py`, `rag_service.py`, `FileDropzone.tsx`, `DocumentsPage.tsx`)**: Added `POST /api/v1/documents/upload-batch` accepting up to `20` files per batch with per-file validation (`<= 10 MB`, `<= 25` PDF pages, `%PDF-` magic bytes, allowed `.pdf/.txt/.md/.csv/.ofx/.qfx`), `SAVEPOINT` per-file fault isolation, deterministic category auto-classification (`Auto-detect per file`), local BM25 `document_chunks` indexing, `document.batch_upload` audit logging, and queued-file chips + batch result badges in `DocumentsPage`.
- **Navigation & Brand Polish (`App.tsx`, `AppShell.tsx`, `favicon.svg`)**: Synced active tab with `window.location.pathname` (`pushState`/`popstate`) so Refresh and Back/Forward preserve the active route, made the top-left `F Fin` brand mark clickable to return to Dashboard (`/`), and updated `/favicon.svg` to the `#2563EB` blue brand mark.
- **Verification**: `66/66` QA tests, `48/48` backend tests, `30/30` frontend tests, live Playwright E2E + screenshot, `gitleaks` 0 leaks, and formal `DEC-021` Director approval.

## [1.0.1] - 2026-11-27

### Fixed
- **Self-Hosted Favicon (`frontend/public/favicon.svg`, `frontend/index.html`)**: Added `#059669` emerald rounded-square geometric `F` SVG favicon (`'self'` CSP compliant) served at `/favicon.svg`.
- **Minimized Sidebar `F` Logo Clipping (`AppShell.tsx`)**: Stacked the collapsed `w-16` sidebar header (`flex-col justify-center gap-1.5 py-2.5 px-2`) so the `F` badge remains 100% centered and unclipped above the expand button.
- **Verification**: `make build-frontend` (`0` errors), `make test-frontend` (`29/29`), live Playwright check + screenshot, `gitleaks` 0 leaks, and formal `DEC-020` Director approval.

## [1.0.0] - 2026-11-27

### Added
- **Alphanso.ai + Monarch Money Wealth OS Synthesis & Executive Dashboard (`AppShell.tsx`, `OverviewPage.tsx`)**: Grouped sidebar (`Dashboard`, `My Advisor`, `Services`, `Accounts`), personalized `Welcome <Name>` header with `Individual | Household` pill, `Account +` CTA, `<MemberAvatar>`, and 2-column executive dashboard (`lg:col-span-8` main + `lg:col-span-4` right rail).
- **Twin 180° Semi-Circle Arc Allocation Gauges (`SemiCircleGauge.tsx`, `portfolio_math.py`, `PortfolioPage.tsx`)**: `Allocation by Asset type` and `Allocation by Account type` rounded-cap SVG gauges with `pct_bps` summing to `10000` (`GET /api/v1/portfolio/summary`) and 2-column dot legends.
- **Federal | State (CA) Taxes Card (`FederalStateTaxCard.tsx`, `tax_service.py`, `TaxPage.tsx`)**: Enriched `GET /api/v1/tax/estimate` with `federal` & `state` (`CA`) sub-objects, 2×2 metric grid with `(i)` tooltips, and `Balance due` + calendar date tile.
- **3-Level Pastel Gradient Cash Flow Sankey (`CashflowSankey.tsx`, `transactions.py`, `CashflowPage.tsx`)**: 3-level `sankey_nodes[]`/`sankey_links[]` hierarchy (`Sources -> Income -> Categories -> Sub-Categories` & `Net Savings`) with `include_transfers` toggle (default `false` excluding internal transfers).
- **Advisor Spotlight Carousel & Upcoming Events (`AdvisorSpotlightCard.tsx`, `UpcomingEventsCard.tsx`, `events.py`)**: Right-rail 3-item Advisor Spotlight carousel and `GET /api/v1/events/upcoming` (`tax_deadline`, `milestone`, `sync_alert`).
- **Verification**: `65/65` QA tests, `46/46` backend tests, `29/29` frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-019` Director approval.

## [0.14.0] - 2026-11-27

### Added
- **Encrypted Document Vault & Dated Versions (`models.py`, `documents.py`, `DocumentsPage.tsx`)**: Added SQLCipher `vault_documents`, `document_notes`, and `document_chunks` tables (`ensure_schema`), `series_key` + monotonic `version_number` grouping, `visibility` (`household` default / `private` opt-out), `<= 10 MB` / `<= 25` PDF page / `%PDF-` magic-byte upload hardening, owner-only `DELETE /api/v1/documents/{id}` with cascade + `audit_logs`, and dedicated `Documents` hub with category filters and version history.
- **User Notes, Agent Directives & Local BM25 RAG (`rag_service.py`, `VaultAskBar.tsx`, `advisor_service.py`)**: 100% local SQLCipher BM25 search (`GET /api/v1/documents/search`) and grounded Q&A (`POST /api/v1/documents/ask`) with boosted `user_note` chunks (`tax_hint`, `cashflow_hint`, `forecast_hint`, `ignore_item`), zero external HTTP/LLM calls, auto-registration of Tax/Portfolio/Statement uploads, and `Ask Your Financial Vault` wired into `DocumentsPage` and `AdvisorPage`.
- **Log Hygiene (`auth.py`, `main.py`)**: Made `POST /api/v1/vault/lock` idempotent on expired/locked sessions (`200 {"locked": true}`) and returned JSON `404` for unknown `/api/*` paths in the SPA catch-all.
- **Verification**: `64/64` QA tests, `45/45` backend tests, `28/28` frontend tests, live Playwright E2E + 2 screenshots, `gitleaks` 0 leaks, and formal `DEC-018` Director approval.

## [0.13.0] - 2026-11-27

### Added
- **Google UKG Spatial Multi-Column PDF Parser & Itemized Paystubs (`pdf_parser.py`, `tax_service.py`, `TaxPage.tsx`)**: Section-scoped `pdfplumber` `extract_tables()` parser with wrapped-label normalization, full itemized `Earnings` / `Deductions (EE+ER)` / `Taxes` breakdown (`breakdown_json`), Mega Backdoor `401K After-Tax`, Employer 401(k) Match, Section 125 Health/FSA, FICA + Additional Medicare + CA VPDI/SDI, and component-aware annualization + 2026 IRS statutory cap clamping (`$24.5k`/`$32.5k` 401k, `$8,750`/`$4,400` HSA, `$72k`/`$80k` 415(c), `$11,439` OASDI).
- **HTML5 Drag-and-Drop (`FileDropzone.tsx`)**: Reusable drag-and-drop file upload component wired across all 5 upload surfaces (`QuickAddModal`, `AccountsPage`/`WatchFolderInbox`, `TaxPage`, `PortfolioPage`, `SettingsPage`).
- **Editable Milestones (`projections.py`, `ForecastPage.tsx`)**: `PATCH /api/v1/projections/milestones/{id}` + inline milestone editor.
- **Historical Wealth Growth (`portfolio_math.py`, `net_worth.py`, `OverviewPage.tsx`)**: `3M | 6M | YTD | 1Y | 3Y | 5Y | ALL` range pills, `cagr_bps`, `yoy_growth[]`, and `POST`/`DELETE /api/v1/net-worth/snapshots` backfill modal.
- **Verification**: `62/62` QA tests, `42/42` backend tests, `27/27` frontend tests, live Playwright E2E + 4 screenshots, `gitleaks` 0 leaks, and formal `DEC-017` Director approval.

## [0.12.0] - 2026-11-26

### Added
- **Cashflow -> Forecast Pipeline & Simplified Sliders (`projection_service.py`, `projections.py`, `ForecastPage.tsx`)**: Interactive Forecast Controls with Annual Growth Rate (`3%–12%`), Inflation (`1%–5%`), Horizon (`5–40 yrs`) sliders, and Cashflow Savings (`Low | Typical | High`) sync (`use_cashflow_savings`, `use_unified_return`, `unified_return_bps`), with collapsed-by-default `"Detailed Per-Account Tweaking (Optional Override)"`.
- **US Population Benchmarks & Engaging Milestones (`projection_service.py`, `ForecastPage.tsx`)**: Embedded local Federal Reserve SCF US Household Net Worth percentiles (`<35` to `75+`: `p50`–`p99`, `current_percentile`, `projected_percentile`, `summary_label`) and enriched milestone cards (`progress_bps`, `years_remaining`, `projected_hit_year`, `years_ahead_or_behind`, `extra_monthly_needed_minor`).
- **5-Pillar Financial Health Score & Actionable Advisor (`advisor_service.py`, `AdvisorPage.tsx`)**: Added `health_score` (`0–100`), `health_grade`, and 5 `health_pillars[]` (`Savings Rate`, `Emergency Fund`, `Portfolio`, `Tax Efficiency`, `Milestones`) plus always-actionable vault-backed insights.
- **Verification**: `59/59` QA tests, `39/39` backend tests, `25/25` frontend tests, live Playwright E2E + 2 screenshots, `gitleaks` 0 leaks, and formal `DEC-016` Director approval.

## [0.11.0] - 2026-11-26

### Added
- **Universal Statement PDF + CSV/OFX Scanner (`statement_scanner.py`, `statements.py`, `QuickAddModal.tsx`)**: Table-aware `pdfplumber` PDF + CSV/OFX scanner (`<= 10 MB`, `<= 25 pages`, `%PDF-`) for Bank, Credit/Debit Card, and Portfolio/401k/HSA/529 statements (`POST /api/v1/statements/scan-preview` + `/commit`) with parser diagnostics and owner-only commit.
- **Local Watch-Folder Real-Time Scanner (`inbox_service.py`, `inbox.py`, `WatchFolderInbox.tsx`)**: `GET`/`PUT /api/v1/inbox/config`, `POST /api/v1/inbox/scan`, `GET`/`DELETE /api/v1/inbox/pending*` with strict path-traversal/system-dir/symlink validation (default `~/FinInbox`), SHA-256 dedupe, and `inbox.updated` SSE events.
- **Workday / Google / ADP / Gusto Tabular Paystub Parser (`pdf_parser.py`, `tax.py`, `TaxPage.tsx`)**: `POST /api/v1/tax/paystubs/preview` + upgraded `ingest` using `pdfplumber` for multi-column `Description | Current | YTD` rows, returning `extracted_fields`, `matched_lines`, and `raw_line_count` with an `"Extracted from PDF"` confirmation panel.
- **Structured Cashflow Modeler (`cashflow_service.py`, `cashflow.py`, `CashflowModeler.tsx`)**: `GET`/`PUT /api/v1/cashflow/model?scope=...` with W-2/income auto-seeding, Big Fixed Expenses, Everyday Small-Expense `Low | Typical | High` range, amortized Sporadic Annual Buckets, and live Projected Monthly Savings & Savings Rate.
- **Verification**: `57/57` QA tests, `37/37` backend tests, `24/24` frontend tests, live Playwright E2E + 4 screenshots, `gitleaks` 0 leaks, and formal `DEC-015` Director approval.

## [0.10.0] - 2026-11-26

### Added & Fixed
- **`"Member"` Slot Name Sync Fix (`crypto.py`, `vault_service.py`)**: `KeyEnvelope.sync_user_metadata` syncs `display_name`, `role`, and `avatar_color` from `users` into `vault.key.json` on `unlock_vault` and profile updates so pre-`v0.4.0` owner slots show their real name instead of `"Member"`.
- **Rich Partner Profiles & Hardened Avatars (`models.py`, `household.py`, `HouseholdPage.tsx`, `MemberAvatar.tsx`)**: Additive `users` profile columns (`avatar_data_url`, `avatar_color`, `employment_status`, `employer_name`, `job_title`, `annual_compensation_minor`, `target_retirement_age`, `notes`), strict self-edit `PATCH /api/v1/household/members/{user_id}/profile` (`403` on cross-user, PNG/JPEG/WebP magic-byte check `<= 512 KB`, SVG rejected `422` per `SEC-10`), and `<MemberAvatar>` in `VaultGate` and `HouseholdPage`.
- **Account Owner Clarity (`accounts.py`, `AccountsPage.tsx`)**: Enriched `AccountDTO` with `owner_display_name`, `owner_avatar_data_url`, `owner_avatar_color`, and `shared_owners[]`; added Owner filter pills (`All | <Owners> | Joint`), inline owner avatar badges, and `<OverlappingAvatars>` (`Joint · A & B`).
- **Verification**: `53/53` QA tests, `33/33` backend tests, `22/22` frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-014` Director approval.

## [0.9.0] - 2026-11-26

### Added
- **Best-in-Class Data Input & Form UX (`frontend/src/components/ui/`, `design-system.md` §5.7)**:
  - `CurrencyInput`: Live thousand-separator `,` formatting with caret preservation, currency symbol prefix (`$`, `€`, `£`, `₹`, `¥`, `C$`, `A$`, `Fr`), whole-unit default (decimals optional on `.`, blocked on 0-decimal `JPY`), clears `"0"`/`"0.00"` on focus, normalizes `$`/`,` on paste, `inputMode="decimal"`, `tabular-nums`, wheel-safe.
  - `NumberInput`, `TextInput`, `Select` (custom chevron, `h-10`, high-contrast `var(--text-primary)`), `Button` (`primary` | `secondary` | `ghost` | `danger` + `loading` spinner), and `SegmentedControl` (`role="radiogroup"`), rolled out across `QuickAddModal`, `AccountsPage`, `CashflowPage`, `TaxPage`, `ForecastPage`, and `PortfolioPage`.
- **Verification**: `50/50` QA tests, `33/33` backend tests, `20/20`+ frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-013` Director approval.

## [0.8.1] - 2026-11-26

### Fixed
- **Legacy Vault & Incomplete Profile Robustness (`#210`)**:
  - `backend/app/db/migrate.py` (`ensure_schema`): Added idempotent `NULL`/empty backfills for legacy `v0.1.0`/`v0.4`-era vaults (`accounts.visibility`, `ownership_scope`, `currency`, `is_active`, `sync_health`, `holdings.cost_basis_method`, `quote_source`, `transactions.is_quarantined`, `currency`, etc.).
  - Null-safe reads and explicit `needs_setup` (`200 OK`) states in `tax_service.py`, `projection_service.py`, `portfolio_math.py`, `accounts.py`, and `advisor_service.py` when paystubs, tax profiles, demographics, or accounts are missing/incomplete.
  - Added top-level & per-route React `ErrorBoundary`, graceful `needs_setup` / empty-state cards (`TaxPage`, `ForecastPage`), and `Number.isFinite` formatting guards (`money.ts`) so `NaN`/`Infinity` never white-screens the UI.
- **Verification**: `50/50` QA tests (including hostile `v0.1.0` legacy fixture across all 10 pages & 46 API calls in all 3 scopes -> `0` HTTP 500s), `31/31` backend tests, `18/18` frontend tests, and `gitleaks` 0 leaks.

## [0.8.0] - 2026-11-26

### Added
- **Future Net Worth Modeling & Visual Milestones (`/api/v1/projections/*`, `ForecastPage`)**: `GET`/`PUT /api/v1/projections/assumptions` (`inflation_bps`, `horizon_years`, per-account `expected_annual_return_bps` & `monthly_contribution_minor`), `GET`/`POST`/`DELETE /api/v1/projections/milestones` (`retirement`, `college_529`, `home`, `sabbatical`, `custom`), and `GET /api/v1/projections/forecast` / `POST /api/v1/projections/simulate` with exact `Decimal` compound growth, Real vs. Nominal toggle, partner/dependent ages, and visual milestone pins on an interactive multi-decade chart.
- **Strictly Local-Only, Read-Only 4-Pillar Financial Advisor (`/api/v1/advisor/*`, `AdvisorPage`, `.agent/skills/financial-advisor/SKILL.md`)**: Evaluates Portfolio, CA MFJ Tax, Cashflow/Flex Budget, and Forecast Milestones 100% locally inside the SQLCipher vault process (zero external LLM calls) with educational disclaimer, deep links, and persistent dismiss (`POST /api/v1/advisor/recommendations/{id}/dismiss`).
- **Verification**: `49/49` QA tests, `28/28` backend tests, `17/17` frontend tests, live Playwright E2E + 2 screenshots, `gitleaks` 0 leaks, and formal `DEC-011` Director approval.

## [0.7.0] - 2026-11-26

### Added
- **Household Demographics (`GET`/`PUT /api/v1/household/demographics`)**: Partner birth years/ages and dependents CRUD with `audit_logs` tracking (`HouseholdPage`).
- **Paystub / W-2 Ingestion & CA MFJ Quarterly Tax Estimator (`/api/v1/tax/*`, `TaxPage`)**: Local-only hardened `pypdf` PDF parser (`<= 10 MB`, `<= 25 pages`, `%PDF-` magic check, zero external fetches/JS) + manual YTD overrides, exact integer-cent 2026 Federal + California MFJ tax brackets (with CA HSA non-conformity & CTC phaseout), IRS/FTB safe-harbor gap, and Q1–Q4 estimated payment schedule.
- **Portfolio Document Ingestion (`/api/v1/portfolio/documents/ingest`, `/api/v1/portfolio/growth-inflows`)**: Brokerage/529/HSA PDF/CSV or manual period ingestion separating **capital inflows vs. organic market growth** (`organic_growth_minor = ending - beginning - net_contributions`, `Decimal` `ROUND_HALF_EVEN` `growth_bps`).
- **Local LAN Access (`ace2b31`)**: `Makefile` (`HOST ?= 0.0.0.0`), `.env.example` (`FIN_HOST=0.0.0.0`), and `is_allowed_host` / `is_allowed_origin` supporting private LAN, `.local`, and `.ts.net` hosts when `local` + `0.0.0.0`.
- **Verification**: `47/47` QA tests, `26/26` backend tests, `16/16` frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-010` Director approval.

## [0.6.0] - 2026-11-26

### Added
- **Edit & Remove Accounts (`PATCH` & `DELETE /api/v1/accounts/{id}`)**: Owner-only account editing (`name`, `institution_id`, `custom_institution_name`, `account_class`, `account_subtype`, `is_liability`, `currency`, `current_balance_minor` with `BalanceSnapshot` upsert, `visibility`, `ownership_scope`, `is_active`, `is_hidden`) and owner-only account deletion with clean child-record cascade, transfer-pair unlinking, duplicate un-suppression, and `audit_logs` tracking (`SEC-24`, `SEC-26`).
- **Other / Custom Providers (`institution_id = "custom"`)**: Added 9th `"Other / Custom Institution"` (`OT`) option in catalog and `QuickAddModal`, supporting `custom_institution_name` and deterministic 2-letter monogram badges.
- **Multi-Currency & Input Ergonomics**: Native ISO-4217 `currency` and `currency_exponent` (`0` for `JPY`/`KRW`, `2` for `USD`/`CAD`/`EUR`/`GBP`/`INR`/`CHF`/`AUD`) with `currency_breakdowns` in Net Worth Summary (no cross-currency 1:1 mixing), high-contrast `var(--text-primary)` form inputs, and whole-unit amount inputs clearing `"0"`/`"0.00"` on focus.
- **Opt-In LAN Hardening**: Loopback-default `docker-compose.yml` (`${FIN_DOCKER_BIND:-127.0.0.1}:8420:8420`), `127.0.0.1` default in `Makefile`/`.env.example`, and cross-platform `socket` `_lan_addresses()` gated strictly on `deployment_mode == "local" and host == "0.0.0.0"`.
- **Verification**: `45/45` QA tests, `24/24` backend tests, `15/15` frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-009` Director approval.

## [0.5.1] - 2026-11-26

### Fixed
- **Interactive Browser Session Capture (`DefaultConnectorTransport`, `SEC-15`)**: Replaced the `local_session` stub in `backend/app/services/connectors.py` with real headed Playwright persistent context (`chromium` / `chrome` / `msedge`) inside an ephemeral directory wiped in `finally`, enforcing `https://` + `allowed_domains` across login/navigations/cookies, capturing session cookies into `VaultService` (`AES-256-GCM` + AAD), failing cleanly (`422`) in headless Linux containers without `DISPLAY`, and implementing read-only `fetch_local_session_data` with `401`/`403`/`429`/redirect circuit breakers.
- **Frontend Interactive Login UX (`QuickAddModal.tsx`, `api-client.ts`)**: Added `210_000ms` timeout and live `"Opening secure browser window on host — complete login & MFA there..."` status banner during Tier A `local_session` connection.
- **Verification**: `43/43` QA tests, `22/22` backend tests, `13/13` frontend tests, `gitleaks` 0 leaks, and formal `DEC-008` Director approval.

## [0.5.0] - 2026-11-26

### Added
- **Windows 10 Docker + Tailscale Serve Packaging (`ADR-004` v2, `SEC-28`, `SEC-35`)**: Multi-stage non-root `Dockerfile` (`fin` UID 10001, `HEALTHCHECK`), hardened `docker-compose.yml` (`127.0.0.1:8420:8420` loopback-only bind, `cap_drop: ALL`, `no-new-privileges:true`, `read_only: true`, zero Docker socket mount), `.dockerignore`, and `docs/deployment/windows10-tailscale.md` (`icacls` NTFS ACLs + `tailscale serve --bg 8420`).
- **Fail-Closed Remote Perimeter & Rate Limiting (`SEC-28`–`SEC-32`)**: `FIN_DEPLOYMENT_MODE=remote` enforces `https://` `FIN_PUBLIC_ORIGIN`, `Host`/`Origin` lock, `127.0.0.1`/`::1`-only trusted `X-Forwarded-*` headers, `Strict-Transport-Security` + `Secure` cookies, SHA-256-hashed session tokens, optional `Cf-Access-Jwt-Assertion` verification, and `SlidingWindowRateLimiter` on `/vault/unlock` & `/vault/init` keyed on both IP and `user_id`/`email` (`429 Retry-After`).
- **Encrypted Backup & Integrity Verification (`SEC-34`)**: `GET /api/v1/system/deployment-status`, `POST /api/v1/vault/backup` (AES-256-GCM `.finbackup` bundle with SQLCipher DB + `vault.key.json` + SHA-256 manifest), `POST /api/v1/vault/backup/verify` (non-destructive AEAD + SHA-256 check), and `SettingsPage` Remote Access & Encrypted Backup UI.
- **Verification**: `43/43` QA tests, `21/21` backend tests, `13/13` frontend tests, live Playwright E2E + 2 screenshots, `gitleaks` 0 leaks, and formal `DEC-007` Director approval.

## [0.4.0] - 2026-11-26

### Added
- **Multi-User Vault & Partner Onboarding (`SEC-23`)**: `GET /api/v1/vault/users` (minimal non-sensitive member picker), `POST /api/v1/vault/unlock` (per-user Argon2id key slot in `vault.key.json` wrapping shared SQLCipher DEK -> per-user `fin_session`), `GET /api/v1/household/summary`, and owner-only `POST /api/v1/household/members` partner enrollment with independent Argon2id DEK slot.
- **Owner-Only Ownership & Visibility (`ADR-003` v2, `SEC-24`–`SEC-26`)**: `PATCH /api/v1/accounts/{id}` (`404` on cross-user `private` IDOR, `403` on non-owner `household` mutation, `shared` -> `visibility='household'` invariant), owner-gated UI controls on `AccountsPage.tsx`, and clean CSRF/SSE/Query cache purge on Lock/Switch User (`SEC-27`).
- **Safe Joint Account Dedup (`ADR-003` §4, `#77`)**: `GET /api/v1/accounts/joint-candidates` (strictly restricted to pairs where both accounts have `visibility = 'household'` — zero private-account leakage), `POST /api/v1/accounts/merge-joint`, and `POST /api/v1/accounts/{id}/unmerge-joint`.
- **Verification**: `40/40` QA tests, `17/17` backend tests, `12/12` frontend tests, live Playwright E2E + 3 screenshots, `gitleaks` 0 leaks, and formal `DEC-006` Director approval.

## [0.3.0] - 2026-11-26

### Added
- **Monarch-Style Flex Budgeting (`GET`/`PUT /api/v1/budgets/flex`)**: Fixed, Non-Monthly, and Flexible buckets with category mappings, exact integer-cent `safe_to_spend_minor = flexible_target_minor - flexible_spent_minor`, month pacing (`expected_pace_bps`, `pace_status`), `?scope=household|mine|partner` honoring `ADR-003` v2, and exclusion of internal transfers, cashflow-excluded, and quarantined transactions.
- **ReDoS-Safe Categorization Rules (`GET`/`POST`/`DELETE /api/v1/rules`, `POST /api/v1/rules/apply`)**: Priority-ordered `contains`/`equals`/`prefix`/`regex` rules with `<= 256` char and nested-quantifier ReDoS rejection (`422 VALIDATION_ERROR`), dry-run preview, and bulk apply.
- **Net Worth & Portfolio Analytics**: `GET /api/v1/net-worth/history` (`1M|3M|6M|YTD|1Y|ALL` with `period_change_minor` and `period_change_bps`) and `GET /api/v1/portfolio/performance` (`top_gainers`/`top_losers`, cost basis, allocation, stale-quote flags).
- **Security Hardening (`#98`)**: Added Basic Auth URL redaction regex (`https?://[^\s:@]+:[^\s@]+@`) to `backend/app/security/logging.py`.
- **Verification**: `39/39` QA tests, `16/16` backend tests, `10/10` frontend tests, live Playwright E2E + 4 screenshots, `gitleaks` 0 leaks, and formal `DEC-005` Director approval.

## [0.2.0] - 2026-11-26

### Added
- **Zero-Cost & Hybrid Institution Sync (`ADR-002` v2, `SEC-13`–`SEC-22`)**:
  - `GET/POST /api/v1/connections`, `POST /{id}/sync`, `POST /{id}/reauth`, `DELETE /{id}` with strict `owner_user_id` isolation (`SEC-26`), `AES-256-GCM` + AAD credential envelope (`SEC-13`), and read-only scope validation (`SEC-14`).
  - **Tier A (`$0`, Zero Dev Keys)**: `LocalSessionSyncAdapter` with isolated ephemeral browser dir wiped in `finally`, strict `https://` institution domain allowlist across all 8 priority institutions, and immediate MFA/CAPTCHA/`401`/`403`/`429` circuit breaker.
  - **Tier B (`$1.50/mo`, Zero Dev Keys)**: `SimpleFINAdapter` with Setup Token claim, post-DNS SSRF guard (`SEC-17`), idempotent sync, and Vanguard back-date quarantine.
  - **Tier C (Opt-in BYOK)**: Pluggable read-only registry for `SnapTrade`, `Schwab Direct`, `Teller`, and `Plaid`.
- **Decoupled Live Market Quotes & Holdings-First Portfolio (`$0`, Zero Dev Keys)**:
  - `MarketDataService` (`yfinance` batched + graceful offline fallback marking `price_is_stale`), `POST /api/v1/quotes/refresh` (`quotes.updated` SSE), and Holdings + Unrealized Gain/Loss (`unrealized_gain_minor`, `unrealized_gain_bps`) default Portfolio view with keyboard-accessible **Holding Detail Drawer**.
- **Couple Defaults (`ADR-003` v2)**: New accounts default to `visibility = 'household'` with 1-click `'private'` opt-out (preserving full `SEC-24`–`SEC-26` isolation), and Joint (`shared`) accounts are excluded from individual `Mine`/`Partner` views.
- **Deployment Target (`ADR-004` v2)**: Locked `v0.5` production target to Windows 10 (Docker Desktop/WSL2, non-root container, Windows NTFS `icacls` ACLs) + Tailscale Serve / Sidecar.
- **Verification**: `33/33` QA tests, `12/12` backend tests, `8/8` frontend tests, live Playwright E2E + 5 screenshots, `gitleaks` 0 leaks, and formal `DEC-004` Director approval.

## [0.1.0] - 2026-11-25

### Added
- **Encrypted Local Vault (`SEC-02`, `SEC-03`, `SEC-12`)**: SQLCipher AES-256 database (`0600`) with multi-slot `vault.key.json` (Argon2id KEK + AES-256-GCM DEK + recovery slot), `HttpOnly; SameSite=Strict` session cookies, idle auto-lock, and append-only `audit_logs`.
- **Hardened Localhost Backend (`backend/`, `SEC-04`–`SEC-09`)**: FastAPI bound to `127.0.0.1:8420`, `Host` header allowlist (DNS rebinding defense), `Origin` + `X-CSRF-Token` validation, strict CSP & `Cache-Control: no-store`, centralized log redaction, and `ViewerContext` SQL isolation (`404` on cross-user private IDOR).
- **Exact Financial Arithmetic (`ADR-001`)**: Signed 64-bit integer minor units (`*_minor` cents) for currency and `Decimal` (`ROUND_HALF_EVEN`) for share quantities and unit prices.
- **8-Institution Importers & Manual Snapshots**: Guided CSV & XXE-safe `defusedxml` OFX/QFX dry-run preview/commit/undo with formula-injection neutralization and `daily_occurrence_ordinal` idempotency across Stanford FCU, Robinhood Banking, Robinhood App, Charles Schwab, Vanguard, my529, HealthEquity, and Chase; plus internal transfer matching.
- **Monarch-Inspired SPA (`frontend/`)**: React 19 + Vite 6 + strict TypeScript + Tailwind CSS v4 with Vault Setup/Unlock gate, Overview Net Worth & Portfolio Pulse, Accounts, Portfolio Allocation & Holdings, Transactions, Cashflow (`d3-sankey`), Household/Settings, `Household | Mine | Partner` Scope Switcher, DOM-redacted `<SensitiveValue>` Privacy Mode (`⌘⇧P`), and SSE `/api/v1/events/sync-stream`.
- **Verification & Governance**: Independent `tests/` suite (23/23 QA, 8/8 backend, 7/7 frontend), `gitleaks` clean, and formal `DEC-002` Director release approval.
