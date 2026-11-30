# Fin — Core User Journeys & Edge-Case UX Specification

> **Role:** UX Design (`docs/ux/user-journeys.md`)  
> **Scope:** Local-first personal & couple portfolio, net worth, banking, and expense tracker (inspired by Monarch Money)  
> **Priority Institutions:** Stanford Federal Credit Union (SFCU), Robinhood Banking, Robinhood (Brokerage/IRA/Crypto), Charles Schwab, Vanguard, my529, HealthEquity, Chase  
> **Companion Doc:** [design-system.md](./design-system.md)

---

## 1. UX Principles & Core Mental Models

1. **Financial Clarity Over Chart Clutter**
   - Every screen answers one primary question above the fold (*"What am I worth today and why did it move?"*, *"Where did our money go this month?"*, *"Are all my accounts healthy?"*).
   - Progressive disclosure: Headline KPI → High-level breakdown → Interactive drilldown drawer/table.
2. **Radical Trust & Provenance Transparency**
   - Users must never guess whether a balance is live, 3 days old, or manually entered.
   - Every institution and aggregated KPI exposes sync freshness, connection type (`Live OAuth`, `Bridge`, `CSV/Manual`), and stale-data warnings without causing false alarm.
3. **Local-First Security Without Daily Friction**
   - All financial data lives locally in an encrypted vault. Unlocking should take `< 2 seconds`, auto-lock protects unattended screens, and **Privacy Mode (`⌘⇧P`)** masks every dollar figure with one click or keystroke.
4. **Effortless Couple / Household Clarity (Zero Double-Counting)**
   - Accounts have explicit ownership (`Mine`, `Partner`, or `Joint`).
   - Switching between **Combined Household**, **Mine**, and **Partner** updates every chart, net worth curve, portfolio holding, and cashflow report seamlessly—with explicit visual chips explaining how Joint accounts are attributed so partners never wonder whether a joint checking account is counted twice.

---

## 2. Core User Journeys

### Journey A: First-Time Local Setup & Vault Unlock

**Goal:** Establish trust immediately ("your data stays on this device"), create an encrypted local vault, configure Solo vs. Couple mode, and reach the first connected account in under 3 minutes.

#### A1. First-Time Setup Flow

| Step | Screen / State | User Action | UX & Security Details |
| :--- | :--- | :--- | :--- |
| **1. Welcome** | Clean full-viewport card | Clicks **Create Local Vault** (or **Explore Demo Mode** with synthetic household data) | Clear trust pillars: *Encrypted locally · Zero cloud tracking · Read-only institution sync*. Demo mode uses an unmistakable top banner (`Demo Data — Exit to Setup`) so users can preview the UX safely. |
| **2. Household Mode** | Solo vs. Couple choice | Selects **Just Me** or **Couple / Household**; enters first name(s) & optional avatar color | Reassure user: *"You can add a partner or adjust sharing anytime in Settings."* Default rules previewed (`Accounts shared by default with Private opt-out · Joint accounts appear in Household view only`). |
| **3. Vault Passphrase** | Encryption setup | Creates Master Passphrase + confirms | Real-time entropy/strength indicator (recommend 4+ word passphrase). Explains clearly: *This encrypts your local database & aggregator tokens. We cannot reset it for you.* |
| **4. Recovery Key** | One-time safety step | Downloads/copies encrypted recovery kit or confirms written backup | Checkbox gate: *"I have saved my recovery key in a safe place."* |
| **5. Security Defaults** | Quick preferences | Sets Idle Auto-Lock (`15 min` default / `30 min` / `1 hr` / `Never`), optional OS Biometric/Keychain unlock (macOS Touch ID if supported), and Privacy Mode shortcut hint (`⌘⇧P`) | Non-overwhelming single card with sensible secure defaults pre-selected. |
| **6. Launchpad** | Connect Priority Institutions | Jumps straight into **Journey B** with the 8 priority institution quick-pick grid | Option to *"Skip for now and explore empty dashboard"* (shows clean guided empty states with primary **Connect Institution** CTA). |

#### A2. Returning Vault Unlock Flow
- **Locked Screen:** Displays only the app mark, local vault name, passphrase input (plus Touch ID button if enabled), and a pre-unlock toggle: **"Unlock in Privacy Mode"** (masks all balances immediately upon entry—useful in coffee shops or during screen shares).
- **Zero Data Leakage:** No cached screenshots, blurred real charts, or recent transaction previews are rendered behind the lock screen; the DOM does not mount financial state until vault decryption succeeds.
- **Error Handling:** Incorrect passphrase shows a calm inline message with subtle shake animation and progressive backoff indicator after repeated failures.

---

### Journey B: Connecting the 8 Priority Institutions (`$0 / Zero-Dev-Key` Sync + Graceful Fallbacks)

**Goal:** Make linking heterogeneous institutions—banks, brokerages, 529 plans, and HSAs—feel seamless without requiring developer API keys or storing raw bank passwords (`ADR-002` v2). Supports:
- **Tier A (`$0`, Zero Dev Keys — Primary):** Interactive Browser-Assisted Session Sync (user logs in & clears MFA once in a local headed browser window; zero passwords/TOTP stored; encrypted read-only session cookies stored in `VaultService`).
- **Tier B (`$1.50/mo`, Zero Dev Keys — Optional Upgrade):** SimpleFIN Bridge (1-paste Setup Token for lowest-flakiness Chase / Stanford FCU sync).
- **Tier C (`$0`, First-Class Fallback):** Guided CSV/OFX/QFX Import & Manual Snapshots.

#### Institution Readiness & UX Mapping

| Institution | Account Types | Primary `$0` UX Path | Optional / Fallback UX | Special UX Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Chase** | Checking, Savings, Credit Cards | Interactive Browser Session Sync | SimpleFIN ($1.50/mo) / CSV-QFX | Prompt calm re-auth if 24h–14d session expires; handle pending vs. posted cleanly. |
| **Charles Schwab** | Brokerage, IRA, Checking | Interactive Browser Session Sync | Schwab Direct ($0) / CSV | Show separate Holdings + Transactions sync; live quotes via `yfinance`. |
| **Vanguard** | Brokerage, IRA, 401(k) | Interactive Browser Session Sync | OFX/CSV Import + Snapshot | Flag if 401(k) portal requires separate login from retail Vanguard. |
| **Robinhood (App)** | Brokerage, IRA, Crypto | Interactive Browser Session Sync | CSV Statement / Manual Holdings | Clearly tag Crypto holdings separately inside Portfolio allocation. |
| **Robinhood Banking** | Cash / Spending / Savings | Interactive Browser Session Sync or CSV | CSV / Manual Balance + Txns | Disambiguate during setup: *"Connect Robinhood Brokerage, Banking, or both."* |
| **Stanford FCU (SFCU)** | Checking, Savings, Auto/Cards | Interactive Browser Session Sync | SimpleFIN ($1.50/mo) / CSV-OFX | Confirmed as Stanford Federal Credit Union (`sfcu.org`). |
| **HealthEquity** | HSA Cash + HSA Investments | Interactive Browser Session Sync / Guided CSV | Periodic Balance Snapshot | Display clear split between **HSA Cash** and **HSA Invested Holdings**. |
| **my529** | Utah 529 Education Plan | Interactive Browser Session Sync / Guided CSV | Quarterly Snapshot with Reminder | Set upfront expectations: *"my529 has no OFX/API—use 1-click session pull or 30s CSV import."* |

#### Step-by-Step Unified Connector Flow

```
[+ Add Institution]
        │
        ▼
┌──────────────────────────────────────────────────────────┐
│ Step 1: Select Institution                               │
│  [Search bar]                                            │
│  Priority Quick-Pick Grid (8 tiles + "Other / Manual")   │
│  Each tile shows subtle capability badge:                │
│  • Session Sync ($0)  • SimpleFIN ($1.50)  • CSV/Manual  │
└───────────────────────────┬──────────────────────────────┘
                            │
                            ▼
┌──────────────────────────────────────────────────────────┐
│ Step 2: Connection Preview & Consent                     │
│  • Shows: Institution (`sfcu.org`, `chase.com`, etc.),   │
│    Strict read-only guarantee, Zero password storage     │
│  • Primary CTA: [Launch Local Sign-In] (or Paste Token)  │
│  • Secondary link: "Prefer offline? Import CSV/OFX or    │
│    track manually →"                                     │
└───────────────┬──────────────────────────┬───────────────┘
                │ (Path B1: Live/Session)  │ (Path B2: Fallback)
                ▼                          ▼
┌────────────────────────────┐  ┌──────────────────────────────┐
│ Path B1: Local Session/Link│  │ Path B2: CSV / Manual Wizard │
│ 1. Opens headed local      │  │ Tab 1: Upload CSV / OFX / QFX│
│    browser (allowlisted    │  │  • Drag-drop file            │
│    https:// domain) — user │  │  • Auto-matched institution  │
│    completes login + MFA   │  │    column preset             │
│    (or pastes SimpleFIN    │  │  • Dedup preview:            │
│    Setup Token)            │  │    "42 new · 8 duplicates    │
│ 2. Session cookies encrypted│  │    skipped"                  │
│    in VaultService; zero   │  │ Tab 2: Quick Snapshot        │
│    plaintext profile left  │  │  • Account name, wrapper     │
│ 3. Sub-Account Checklist:  │  │    (529/HSA/Cash/Brokerage)  │
│    ☑ Checking ••4821       │  │  • Current balance + optional│
│    Assign Owner & Vis:     │  │    holdings rows (ticker/qty)│
│    [Mine | Partner | Joint]│  │  • Set update reminder:      │
│    Default: Household      │  │    [Monthly | Quarterly | Off]│
│    (opt-out: Private)      │  │                              │
└───────────────┬────────────┘  └──────────────┬───────────────┘
                └──────────────┬───────────────┘
                               ▼
┌──────────────────────────────────────────────────────────┐
│ Step 3: Confirmation & Health Summary                    │
│  • Displays imported accounts, initial balances, and     │
│    auto-detected transfers (e.g., "3 transfers linked")  │
│  • CTAs: [Add Another Institution]  [Go to Overview]     │
└──────────────────────────────────────────────────────────┘
```

**Key UX Safeguard for Aggregator Failures:**  
If a live OAuth/aggregator connection fails mid-flow (e.g., institution outage, unsupported MFA challenge, or user cancels OAuth), the error modal **never dead-ends**. It offers:
1. **Retry Connection**
2. **Try Alternate Connector** (when backend supports a secondary provider, e.g., SimpleFIN vs. Plaid)
3. **Import via CSV / Track Manually** (seamless handoff to Path B2 with institution pre-selected).

---

### Journey C: Daily Net Worth & Portfolio Command Center

**Goal:** Deliver a calm, 10-second daily financial check-in on `/` (Overview) with one-click depth into `/portfolio` and `/accounts`.

#### C1. Persistent Global Command Bar (Visible Across App)
```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Overview        [ Household | Alex | Sam ]   ● Synced 4m ago   👁   +   🔒  │
└─────────────────────────────────────────────────────────────────────────────┘
```
- **Scope Switcher:** `Household` (default in couple mode) | `Partner A` | `Partner B`. Always visible so the user never misreads an individual number as combined or vice versa.
- **Sync Status Pill:**
  - Green dot + `Synced 4m ago` (click opens the **Sync Health Drawer** showing per-institution timestamps + **Sync All Now** button).
  - Amber dot + `1 institution needs attention` when MFA re-auth or stale >24h occurs.
- **Privacy Toggle (`👁` / `⌘⇧P`):** Instantly masks/unmasks all dollar values and share quantities across the viewport.
- **Quick Add (`+`):** Opens quick action menu (*Connect Institution*, *Import CSV*, *Add Manual Transaction*, *Update Snapshot*).
- **Lock Vault (`🔒`):** Immediately locks session and clears decrypted state.

#### C2. Overview (`/`) Hierarchy
1. **Actionable Attention Strip** *(conditional—collapsed completely when everything is healthy)*:
   - Single-line subtle banner for high-value actions only: e.g., *"HealthEquity needs MFA verification · [Reconnect]"* or *"12 transactions waiting for review · [Review]"*.
2. **Hero Net Worth Card (Left 8 cols on desktop):**
   - Label: `Net Worth` + subtle scope pill (`Combined Household`).
   - Primary Figure: `$842,650` (tabular numerals, whole dollars; hover shows exact cents `$842,650.42`).
   - Period Delta: `▲ +$18,420 (+2.23%)` over selected range (`1M`, `3M`, `YTD`, `1Y`, `ALL`).
   - Interactive Area Chart: Scrubbing horizontally updates the hero figure and date live. Subtle toggle to show `Net Worth` vs. `Assets & Liabilities` overlay.
   - Footer metadata: *"Includes 7 live accounts & 1 manual snapshot (my529, updated 12d ago)"*.
3. **Balance Sheet Snapshot Card (Right 4 cols on desktop):**
   - Stacked summary rows (each clickable to filter `/accounts` or `/portfolio`):
     - **Cash & Banking** (SFCU, Robinhood Bank, Chase Checking)
     - **Investments** (Robinhood, Schwab, Vanguard Taxable)
     - **Retirement & Tax-Advantaged** (IRA, 401k, my529, HealthEquity HSA)
     - **Credit Cards & Liabilities** (Chase Cards, Loans — clearly styled in muted negative/debt tone)
   - Horizontal stacked proportion bar at bottom of card.
4. **Second Row (2 equal 6-col cards):**
   - **Portfolio Pulse:** Total invested value, Day Change (`▲ +$1,140 / +0.16%`), Top 3 Movers today, and direct link `Open Portfolio →`.
   - **Month-to-Date Cashflow:** Income vs. Spending progress bar, Net Savings `$3,820 (34% savings rate)`, and top 3 spending categories vs. 3-month average, with link `Open Cashflow →`.
5. **Third Row:** **Recent Transactions** (last 6 posted/pending items with inline category pill and quick `Review All →` link).

#### C3. Portfolio Deep-Dive (`/portfolio`)
- **Top Strip:** Invested Value, Unrealized Gain/Loss (`$` and `%`), Day Change, Cash Drag (% sitting in brokerage sweep cash).
- **Asset Allocation Section:**
  - Toggle between **By Tax Wrapper** (`Taxable Brokerage`, `Retirement/IRA`, `529 Education`, `HSA`, `Cash`) and **By Asset Class** (`US Equity`, `Intl Equity`, `Fixed Income`, `Cash`, `Crypto`, `Other`).
  - Clicking a slice cross-filters the Holdings Table below (with a clear active filter chip `Filtered by: HSA (HealthEquity) [×]`).
- **Default Portfolio View (`v0.2` Locked):** Holdings table + **Unrealized Gain/Loss** (`$` and `%`) prominently visible by default, with a click-through **Holding Detail Drawer** for cost-basis method, lot breakdown (when available), and allocation specifics.
- **Holdings Table:**
  - Grouping switcher: `Merged by Symbol` (e.g., aggregates `VTI` held in Vanguard + Schwab into one expandable row) | `By Account` | `By Institution`.
  - Columns: Symbol & Name, Owner badge, Account(s), Qty, Last Price, Day Chg %, Market Value, Unrealized Gain/Loss ($ & %), Portfolio Weight %.
  - Clicking a holding opens a right-hand **Holding Detail Drawer** showing per-account breakdown, cost basis (when available), and allocation impact.

---

### Journey D: Expense, Cashflow & Categorization Review

**Goal:** Give Monarch-level speed and clarity for reviewing spending, spotting anomalies, and keeping categories clean with minimal manual effort.

#### D1. Monthly Cashflow & Flex Budgeting (`/cashflow`, `v0.3`)
- **Month Switcher:** `< November 2026 >` + toggle for `Monthly` vs. `Quarterly` vs. `Yearly`.
- **Headline Summary Strip:** `Total Income` | `Total Expenses` | `Net Cashflow` | `Savings Rate %`.
- **Monarch-Style Flex Budgeting (`v0.3` Locked):**
  - Groups monthly spending into 3 intuitive buckets above category details:
    1. **Fixed** (Rent/Mortgage, Utilities, Insurance, Subscriptions)
    2. **Non-Monthly** (Travel, Annual Taxes, Car Maintenance — smoothed with rollover/reserve tracking)
    3. **Flexible ("Safe to Spend")** — single progress bar showing remaining discretionary budget for the month (`$1,240 left of $2,800 · 9 days remaining`).
- **Primary Visualization Switcher:**
  - **Breakdown (Default):** Horizontal category bar chart with 3-month rolling average tick marks (instantly shows *"Dining is 28% above your 3-month average"*).
  - **Cashflow Flow (Sankey):** Visual stream from Income sources → Expense groups + Savings/Investments (including transfers to 529/HSA/Brokerage clearly shown as *Savings & Investing*, not *Spending*).
  - **Trends (6M/12M):** Grouped Income vs. Expense bars with Net Savings line.
- Clicking any category opens filtered transactions for that month & category.

#### D2. Transactions Ledger & Fast Review Queue (`/transactions`)
- **Quick Filter Tabs:** `All` | `Needs Review (12)` | `Pending (4)` | `Transfers` | `Duplicates (1)`.
- **Search & Facets:** Instant search by merchant/note, plus filters for Account, Institution, Category, Owner (`Mine`/`Partner`/`Joint`), Amount range, and Date range.
- **Inline Editing & Keyboard Triage:**
  - Clicking Category opens searchable category popover (grouped into Income, Essential, Discretionary, Savings/Transfers).
  - Keyboard shortcuts when a row is focused: `J`/`K` move down/up, `R` mark reviewed, `C` edit category, `S` split transaction, `H` hide from cashflow.
  - **Auto-Rule Prompt (Non-intrusive Toast):** After recategorizing a merchant (e.g., `WHOLEFDS #1024 → Groceries`), show a 6-second bottom toast: *"Always categorize 'WHOLEFDS' as Groceries? [Create Rule] [Dismiss]"*.
- **Transaction Detail & Split Drawer:**
  - Shows original bank description, cleaned merchant name, account & sync provenance, notes, tags, and **Split Transaction** builder (split across multiple categories OR split a single-card charge between Partner A & Partner B for fair couple tracking).
- **Bulk Action Bar:** Selecting ≥2 rows reveals floating bottom bar: `Set Category`, `Mark Reviewed`, `Assign Owner/Split`, `Mark as Transfer`, `Hide from Cashflow`.

---

### Journey E: Couple / Household Onboarding & View Switching

**Goal:** Allow two partners to track individual accounts and shared household finances side-by-side with complete mathematical clarity and zero double-counting.

#### E1. Couple Onboarding & Profile Setup (`/household`)
- **Local-First Partner Model (v0.1–v0.4):** Both partners operate inside the local household vault with distinct profiles (`Alex` — indigo avatar, `Sam` — teal avatar). Designed so future remote sync (v0.5) maps cleanly to authenticated partner logins without changing account ownership semantics.
- **Account Assignment Matrix:** A clean table listing every connected account across all institutions with a 3-way segmented control per row:
  - `Alex` (Individual)
  - `Sam` (Individual)
  - `Joint` (Shared Household)
- **Joint Attribution Rule (`v0.2` Locked):**
  - *"How should Joint (`shared`) accounts appear when viewing an individual lens (`Mine` or `Partner`)?"*
  - **Locked Default: Excluded from Individual Views.**
    - `Combined Household` = `Mine (100%) + Partner (100%) + Joint (100%)` (counted once, zero double-counting).
    - `Mine` = strictly `Mine` individual accounts (Joint accounts are excluded—no 50/50 split clutter).
    - `Partner` = strictly `Partner` individual accounts (Joint accounts are excluded).
- **Sharing-by-Default with Private Opt-Out (`SEC-24`–`SEC-26`):**
  - Newly added accounts default to **`Household` (Shared by default)** for effortless couple onboarding.
  - Any individual account can be toggled to **`Private`** (opt-out) at creation or anytime on `/accounts`: when marked `Private`, server-side authorization excludes it completely from the partner's `Combined Household` and `Partner` views (zero balance leakage in aggregated totals or charts) and shows a subtle non-leaking note only to the owner (*"Includes 1 private account hidden from partner"*).
  - Switching active user/scope or locking the vault purges client query caches immediately.

#### E2. Switching Views (`Household` | `Mine` | `Partner`)
- **Persistent Segmented Control** in the top bar:
  - Active scope displays a subtle top accent line (2px) or tinted pill (`Household` in indigo, `Mine` in sky-blue, `Partner` in violet) so the active lens is unmistakably clear in peripheral vision.
- **Zero Double-Counting Safeguards:**
  1. **Clean Individual Lens:** Viewing `Mine` or `Partner` shows only that partner's individual accounts—Joint accounts appear exclusively in `Household` with a crisp `Joint` badge.
  2. **Deduplicated Shared Connections:** If both partners connect the *same* Chase Joint Checking account via separate bank logins, the onboarding & sync engine detects identical account mask + institution + balance (across `household`-visible accounts) and prompts: *"Looks like Chase Checking ••4821 is already connected as a Joint account. Merge into one shared account so it isn't double-counted?"*
  3. **Partner-to-Partner Transfers:** Transfers between Partner A's SFCU account and Partner B's Chase account (or to Joint Checking) are auto-flagged as `Household Transfer` in Combined view (neutralized from Household Cashflow) while remaining visible when inspecting an individual partner's cashflow.

---

## 3. Critical Edge Cases & Trust States

### 3.1 MFA / Re-Authentication Prompts
- **Trigger:** Aggregator returns `ITEM_LOGIN_REQUIRED`, expired OAuth consent (e.g., Schwab/Chase token expiry), or MFA challenge (e.g., HealthEquity/SFCU).
- **UX Behavior:**
  - Never pop an unsolicited blocking modal on app load.
  - Show an amber status dot on the global Sync Pill (`1 account needs attention`) and a dismissible top banner on Overview & Accounts: *"HealthEquity requires a quick re-authentication to resume syncing. Your existing balances and history are safe."* + `[Reconnect]` CTA.
  - On `/accounts`, the affected institution card shows a `Re-auth Required` badge and preserves the last known balance with timestamp (`Last synced Nov 22`).
  - Clicking `[Reconnect]` launches the provider's **update mode** (re-authenticates in place without duplicating accounts or breaking transaction history/categories).

### 3.2 Stale Connection States & Freshness Tiers
Balances should **never silently look fresh when stale**, and a broken sync must **never zero out an account** and cause a scary cliff drop in the Net Worth chart.

| State | Threshold | Visual Indicator | Impact on Net Worth & Charts | Recovery Action |
| :--- | :--- | :--- | :--- | :--- |
| **Live / Fresh** | `< 6h` (live) or `< 30d` (manual) | Subtle green dot + relative time (`4m ago`) | Included normally | Manual `Sync Now` available |
| **Aging** | `6h – 24h` (live) | Neutral gray timestamp (`14h ago`) | Included normally | Auto-syncs on next schedule or click |
| **Stale** | `> 24h` (live) or `> 30d` (manual reminder due) | Amber pill (`Stale · 3d ago`) | Included using last known balance; Net Worth chart renders trailing segment as subtle dashed line + tooltip note: *"Includes 1 stale account (my529)"* | `[Sync Now]` for live; `[Update Balance / Import CSV]` for manual |
| **Disconnected / Error** | Sync failed ≥ 2x or revoked | Soft coral/red pill (`Sync Error`) | Last known balance **retained** with dotted underline + hover tooltip (*"Using balance from Nov 18 — reconnect to update"*). User can toggle "Exclude from Net Worth" in account settings if closed. | `[Reconnect]` or `[Switch to CSV Import]` |

### 3.3 Pending vs. Posted Transactions
- **Visual Distinction:** Pending transactions render with a muted `Pending` pill, italic date (`Pending · Nov 25`), and slightly lower text contrast (`text-secondary`) so users immediately separate unsettled charges from cleared history.
- **Cashflow Calculation:** Pending expenses are **excluded** from finalized monthly cashflow totals by default (to avoid tip adjustments and duplicate holds skewing analytics), with an explicit subtle toggle on `/cashflow` (*"Include 4 pending ($184)"*).
- **Credit Card Balance Clarity:** On credit card detail views (e.g., Chase Sapphire), show both `Current Balance` and `Pending Charges` so the user understands why the card balance differs from posted transactions.
- **Reconciliation Guarantee:** If a user categorizes, tags, or adds a note to a *pending* transaction, when the *posted* transaction arrives (even with a slightly adjusted restaurant tip amount or +1–3 day date shift), the reconciliation match transfers the user's category, note, split, and reviewed state automatically.

### 3.4 Duplicate & Internal Transfer Detection
- **Internal Transfers (Avoiding Cashflow Inflation):**
  - Pairs matching opposite-sign amounts within a 5-day window across user accounts (e.g., `SFCU Checking -$2,400` ↔ `Chase Card Payment +$2,400`, or `Chase -$1,000` ↔ `Robinhood Brokerage +$1,000`, or `SFCU -$500` ↔ `my529 +$500`).
  - Automatically categorized as `Transfer` (or `Investment Contribution` for Brokerage/IRA/529/HSA inflows) and **excluded from Spending/Income totals** (while Investment Contributions appear in the dedicated *Savings & Investing* bucket on Cashflow).
  - Visually linked with a subtle `⇄` icon; clicking reveals the paired counterpart transaction and an `"Unlink — this is not a transfer"` override.
- **Duplicate Transaction Resolution:**
  - Triggered when CSV import overlaps with aggregator data, or an aggregator re-emits a settled transaction with a new ID.
  - Potential duplicates appear in the `Duplicates` tab on `/transactions` (never silently deleted without high-confidence exact ID match).
  - **Side-by-Side Merge Modal:** Displays Transaction A (Source, Date, Amount, Category, Notes) vs. Transaction B, with 3 clear choices:
    - **Merge (Recommended):** Keeps the authoritative live/posted record while preserving any manual category/notes.
    - **Keep Both:** Marks pair as distinct (e.g., bought two identical $5.50 coffees on the same day).
    - **Delete Duplicate.**

### 3.5 Privacy Mode & Idle Auto-Lock Edge Cases
- **Privacy Mode (`⌘⇧P`):**
  - Masks all monetary values (`$•••,•••`), account last-4 digits (`••••`), and share quantities (`••• sh`) across KPIs, tables, drawers, and chart axis ticks/tooltips.
  - Preserves **percentages** (`+2.23%`, `34% savings rate`) and relative chart shapes by default so users can still discuss allocation/trends safely, with a Settings toggle for **"Strict Privacy Mode"** (also blurs chart lines/bars).
  - Persists cleanly across route transitions and shows a subtle active pill in the header (`Privacy On`).
- **Idle Auto-Lock:**
  - 60 seconds before locking, displays a non-intrusive toast: *"Vault will lock in 60s due to inactivity · [Stay Unlocked]"*.
  - On lock, unmounts sensitive React state from memory and transitions immediately to the clean Vault Unlock view.

---

## 4. `v0.6.0` Quick Fixes & Fast-Follow Journeys (`v0.7.0–v0.8.0`)

### 4.1 `v0.6.0` Account Management, Custom Providers, Multi-Currency & Input Ergonomics
- **Edit & Remove Accounts (`/accounts`):**
  - Owner-only **Edit** button opens a clean slide-over/modal to update `name`, `institution_id` / custom provider name, `account_class`, `currency`, current balance, `visibility` (`Household` | `Private`), and `ownership_scope` (`Individual` | `Joint`).
  - Owner-only **Remove Account** triggers a clear confirmation dialog stating whether balances/history will be removed and reminding the user of undo/backup safety.
- **Other / Custom Providers (`QuickAddModal` & `/accounts`):**
  - 9th quick-pick tile: **Other / Custom Institution**, revealing a `Provider Name` input and generating a deterministic 2-letter monogram badge (`InstitutionBadge`) so non-priority banks, foreign accounts, or manual assets feel first-class.
- **Multi-Currency Accounts:**
  - Account creation & editing support selecting `currency` (`USD`, `CAD`, `EUR`, `GBP`, `INR`, `JPY`, etc.).
  - Account rows format amounts in their native currency via `Intl.NumberFormat` (e.g., `€12,400`, `₹8,50,000`) with non-USD badges and clean per-currency / FX-aware summary handling in Net Worth.
- **Amount & Text Input Ergonomics:**
  - All `<input>`, `<select>`, and `<textarea>` controls MUST use explicit high-contrast foreground (`var(--text-primary)` / `#111827` in light mode, `#F3F5F8` in dark mode) on `var(--bg-surface)`.
  - Amount inputs default to **whole units** (no forced `.00` decimal suffix; accepts `.` if the user types decimals) and **clear default `"0"`/`"0.00"` to `""` on focus** (restoring placeholder `"0"` on blur if left empty).

### 4.2 `v0.7.0` Household Demographics, Tax Estimator & Portfolio Inflow Tracking
- **Partner Ages & Dependents (`/household`):**
  - Simple profile inputs for Partner A & Partner B ages (or birth year) + Dependents list (name + age/target college year) to power retirement, 529, and CA MFJ tax calculations.
- **Rich Member Profiles & Account Owner Display (`v0.10.0`):**
  - **Vault Unlock Picker:** Always displays each member's real `display_name` (auto-synced from `users` to `vault.key.json`), `role`, and `<MemberAvatar>` (uploaded photo or colored monogram).
  - **Profile Editor (`/household`):** Each member can edit their Display Name, Avatar Photo (PNG/JPEG/WebP `<= 512 KB`) or Accent Color, Birth Year, Employment Status, Employer, Job Title, Annual Compensation, Target Retirement Age, and Notes.
  - **Accounts Owner Clarity (`/accounts`):** Every account row displays the owner's avatar + name (or overlapping partner avatars + `Joint · <A> & <B>` for shared accounts) plus an Owner filter strip (`All | <A> | <B> | Joint`).
- **Paystub / W-2 / YTD PDF Ingestion & CA MFJ Quarterly Tax Estimator (`/taxes` or Cashflow sub-view):**
  - Drag-drop latest paystub / W-2 / YTD PDF (per partner) with structured extraction preview + manual override fallback.
  - Displays **Federal + California (MFJ)** YTD withholding vs. projected liability, Safe-Harbor threshold, and **Quarterly Estimated Tax Due** (`Q1–Q4`) with clear assumptions.
- **Portfolio Document Ingestion (Capital Inflows vs. Organic Growth):**
  - Statement/PDF upload extracts net contributions/withdrawals so Portfolio Analytics separates **Capital Inflows** from **Organic Market Growth** (true time-weighted / money-weighted return clarity).

### 4.3 `v0.8.0` Future Net Worth Modeling & Agent-Driven Financial Recommendations
- **Future Net Worth Modeling & Visual Milestones (`/projections` or Overview sub-view):**
  - Interactive projection curve combining current balances, per-account expected annual growth rates, monthly contributions, and partner/dependent ages.
  - Visual milestone pins along the timeline (e.g., *Child College (Age 18)*, *Home Purchase*, *Early Retirement (Age 55)*) with scenario sliders (`Conservative / Base / Growth`).
- **Agent-Driven Financial Recommendations (`/insights`):**
  - Read-only, explainable recommendation cards generated locally from vault data (Portfolio rebalancing / cash drag alerts, CA MFJ tax-loss harvesting / 401(k)/HSA/529 headroom, and Flex Budget pacing nudges) — every card cites exact numbers and never executes financial mutations.

### 4.4 `v0.11.0` Universal Statement Scanner, Tabular Paystub Preview & Cashflow Modeler
- **Universal Statement PDF/CSV/OFX Scanner & Watch-Folder Inbox (`QuickAddModal` & `/accounts`):**
  - **Primary Tab (`Statement PDF / CSV / OFX`):** Drag-drop bank, credit/debit card, or brokerage/401(k)/HSA/529 PDF/CSV/OFX statements. Preview displays detected statement type (`Bank`, `Credit Card`, `Portfolio`), extracted balance, transaction/holding row count, and parser diagnostics before 1-click **Commit**.
  - **Real-Time Watch-Folder Inbox (`/accounts`):** Displays pending files dropped into the configured local folder (default `~/FinInbox`) with `Scan Now` + SSE `inbox.updated` live refresh and 1-click **Review & Commit** per file. SimpleFIN ($1.50/mo) remains available as an optional auto-sync tab.
- **Workday/Google Tabular Paystub PDF Preview (`/tax`):**
  - Selecting a PDF calls `/api/v1/tax/paystubs/preview` immediately and renders an **"Extracted from PDF"** confirmation card showing `raw_line_count`, `extracted_fields`, and `matched_lines` while auto-populating `CurrencyInput` fields for instant visual verification before saving.
- **Structured Cashflow Modeler (`/cashflow`):**
  - **Hero Summary:** `Monthly Income`, `Fixed Expenses`, `Everyday Spend (Low / Typical / High)`, `Sporadic Reserve`, and **`Projected Monthly Savings (Low / Typical / High)`** + `Savings Rate %`.
  - **4 Clean Sections:**
    1. **Income Streams** (W-2 base/net per partner auto-seeded from paystubs/profiles, bonus/RSU cadence, other income).
    2. **Big Fixed Expenses** (Mortgage/Rent, Childcare, Utilities, Insurance, Auto).
    3. **Everyday Small Expenses Range** (`Low` / `Typical` / `High` `CurrencyInput`s + interactive scenario selector).
    4. **Sporadic / Annual Buckets** (Travel, Home Maintenance, Annual Taxes, Gifts, Medical — `annual_amount_minor` automatically amortized to monthly reserve).

### 4.5 `v0.12.0` Cashflow-Fed Slider Forecast, US Benchmarks & Financial Health Advisor
- **Simplified, Interactive Slider Forecast (`/forecast`):**
  - **4 Intuitive Sliders:** `Growth Rate (3%–12%)`, `Monthly Savings` (with `Cashflow Sync: Low | Typical | High` pill or manual override), `Inflation (1%–5%)`, and `Horizon (5–40 yrs)` updating the projection smoothly.
  - **Progressive Disclosure:** Per-account growth/contribution overrides live inside a collapsed-by-default **"Detailed Per-Account Tweaking"** section so the primary experience stays calm and uncluttered.
  - **US Population Benchmark Card (Federal Reserve SCF):** Displays household age bracket (`<35`, `35–44`, `45–54`, etc.), `Top X%` standing pill, current vs. projected percentile markers along a `P50 / P75 / P90 / P95 / P99` bar, and clear Fed SCF attribution.
  - **Engaging Milestone Cards:** Category icon/emoji, progress bar (`progress_bps`), years-ahead/behind countdown badge, and interactive chart pins.
- **Functional Financial Health & Actionable Advisor (`/advisor`):**
  - **Financial Health Score (0–100) Hero Card:** Score ring/badge + grade (`Excellent | Strong | Building | Needs Attention`) + 5 pillar score bars (`Savings Rate`, `Emergency Fund`, `Portfolio`, `Tax Efficiency`, `Milestones`).
  - **Always-Actionable Insights:** Quantified vault-backed recommendations with deep links and dismiss controls (never an empty/dead Advisor tab).

### 4.6 `v0.13.0` Itemized Paystub Breakdown, Editable Milestones & Historical Wealth Growth
- **Itemized Google UKG / Multi-Column Paystub Breakdown (`/tax`):**
  - Displays full parsed **Earnings** (Regular, Annual/Spot/Peer Bonus, GSU/RSU, HSA ER Seed, Stipends), **Deductions (EE + ER)** (401k Pre-Tax + Employer Match, Mega Backdoor After-Tax 401k, HSA, Section 125 Medical/Dental/Vision/FSA, RSU Delivery Offset), and **Taxes** (Fed, CA State, Social Security, Medicare, CA VPDI/SDI) in clean, scannable tables without clutter.
  - Clearly distinguishes `YTD As-Is` (full-year summary) vs. `Annualize Regular` paystub modes.
- **Editable Life Milestones (`/forecast`):**
  - Every milestone card has an **Edit** button opening a clean modal/inline editor (`CurrencyInput`, `NumberInput`, `Select`, `Button`) to update title, category, target year, target amount, one-time impact, and linked person.
- **Historical Wealth Growth Over Time (`/overview`):**
  - Multi-year range pills (`3M | 6M | YTD | 1Y | 3Y | 5Y | ALL`), **Total Change (`+$` / `+%`) + Annualized CAGR** badges, **Year-over-Year Wealth Growth** strip, and **"Log Historical Point"** modal (`CurrencyInput` + date picker) to backfill past wealth snapshots cleanly.

### 4.7 `v0.14.0` Dedicated Documents Vault, Dated Versions, Notes & Local RAG
- **Dedicated `Documents` Hub (`/documents`):**
  - **Category Filter Tabs with Counts:** `All`, `Paystubs & W-2s`, `Tax Returns`, `Bank & Card Statements`, `Portfolio Statements`, `Insurance & Benefits`, `Other`.
  - **Unified Upload (`<FileDropzone>`):** Drag-and-drop PDF/CSV/OFX/TXT with category, document date, optional series linking (creates `v1`, `v2`, `v3`), and initial user note/directive. Documents uploaded via Tax or Portfolio auto-appear here.
  - **Versioned Document Cards:** Displays latest version badge (`v3 · 2026-11-15`), expandable **Dated Version History (`v1`, `v2`, `v3`)**, and **Notes & Agent Directives** (`General`, `Tax Hint`, `Cashflow Hint`, `Forecast Hint`, `Ignore Item`).
- **Ask Your Financial Vault (100% Local Encrypted RAG — `/documents` & `/advisor`):**
  - Natural-language search & Q&A bar (`POST /api/v1/documents/ask`) returning a grounded answer with clickable **Source Citations** (document title, category, date, version, snippet, and `User Note` badge when boosted from a user comment).
  - Strictly honors `ViewerContext` (`Private` documents and their chunks are never surfaced to the other partner).

---

## 5. Resolved UX Decisions & Frontend/Product Alignment Checklist

1. **SFCU Disambiguation:** *(Resolved)* Confirmed by user as **Stanford Federal Credit Union (Stanford FCU, `sfcu.org`)**.
2. **Couple Visibility & Joint Account Default (`v0.2` Locked):** Newly added accounts default to **`Household` (Shared by default)** with `Private` opt-out per account (`SEC-24`–`SEC-26`). Joint (`shared`) accounts are **excluded from `Mine`/`Partner` individual views** (shown in `Combined Household` only).
3. **Portfolio & Budgeting (`v0.2–v0.3` Locked):** Portfolio defaults to **Holdings + Unrealized Gain/Loss** with drill-down detail drawer; `v0.3` budgeting uses **Monarch-style Flex Budgeting** (Fixed, Non-Monthly, Flexible "Safe to Spend").
4. **Deployment Target (`v0.5` Locked):** Self-hosted on **Windows Server** accessed via **Tailscale Serve** (HTTPS over tailnet) — UI/UX requires no public-auth complexity beyond Tailscale identity + local vault session.
5. **Frontend Implementation Alignment (`@frontend`):**
   - Global Scope (`household | mine | partner`), Timeframe, and Privacy Mode must live in top-level app state (non-sensitive preferences only; no balances in `localStorage`).
   - All numeric displays must use a unified `<SensitiveValue>` component supporting `tabular-nums`, hover-for-cents, Privacy Mode DOM text redaction, and `aria-label` masking.
   - All Institution/Account cards must consume a standardized `SyncHealth` status enum (`fresh | aging | syncing | stale | mfa_required | error | manual`) so staleness cues are 100% consistent across Overview, Accounts, Portfolio, and Cashflow.
