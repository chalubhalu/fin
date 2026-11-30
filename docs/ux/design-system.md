# Fin — Design System, Information Architecture & Visualization Spec

> **Role:** UX Design (`docs/ux/design-system.md`)  
> **Scope:** Visual tokens, IA & navigation, accessible financial visualizations, light/dark themes, responsive layout, and privacy mode specifications  
> **Companion Doc:** [user-journeys.md](./user-journeys.md)

---

## 1. Visual Philosophy & Aesthetic Direction

- **Editorial Financial Calm:** Inspired by Monarch Money, Linear, and Stripe—clean surfaces, crisp `1px` borders, generous whitespace, and disciplined typographic hierarchy so multi-institution finances feel reassuring rather than overwhelming.
- **Number-First Legibility:** Every financial number uses `font-variant-numeric: tabular-nums lining-nums` so columns align vertically and figures never jitter during live chart scrubbing or sync updates.
- **Comprehension Over Chart Clutter:**
  - Maximum **1 primary takeaway per visualization card**.
  - Never use 3D charts, dual Y-axes, heavy drop shadows, or >6 rainbow slices in a pie/donut.
  - Always pair semantic color with shape/direction (`▲ +2.4%`, `▼ -$120`) for WCAG and colorblind accessibility.
- **Honest Data Affordances:** Stale syncs, manual snapshots, pending transactions, and joint splits have distinct, subtle, consistent visual signatures across the entire app.

---

## 2. Information Architecture & Navigation Layout

### 2.1 Sitemap & Primary Navigation

| Nav Item | Route | Primary User Question | Key Modules |
| :--- | :--- | :--- | :--- |
| **Overview** | `/` | *"What is our net worth today, how did it move, and what needs attention?"* | Attention Strip, Hero Net Worth Chart, Balance Sheet Summary, Portfolio Pulse, MTD Cashflow, Recent Transactions |
| **Accounts** | `/accounts` | *"Are all 8+ institutions healthy, synced, and accurately owned?"* | Institution Health Cards, Sync All, Connect New Institution, CSV Import, Account Ownership & Balance List |
| **Portfolio** | `/portfolio` | *"How is our wealth allocated across taxable, IRA, 529, HSA, and cash?"* | Performance KPIs, Dual-Lens Asset Allocation (Wrapper vs. Asset Class), Sortable/Groupable Holdings Table, Holding Drawer |
| **Transactions** | `/transactions` | *"What came in and went out, and what needs review?"* | Review Queue, Searchable Ledger, Inline Categorization, Splits, Transfer Links, Duplicate Resolver, Auto-Rules |
| **Cashflow** | `/cashflow` | *"Are we saving on target, and where did our money go this month?"* | Monthly Income/Expense/Savings Strip, Category Bars vs. 3M Avg, Cashflow Sankey, Multi-Month Trends |
| **Household** *(utility)* | `/household` | *"How are partner profiles and joint accounts configured?"* | Partner Profiles, Account Ownership Matrix (`Mine`/`Partner`/`Joint`), Joint Split Rules (50/50 vs. Custom vs. Exclude) |
| **Security & Settings** *(utility)* | `/settings` | *"How is my local vault protected and backed up?"* | Vault Passphrase & Auto-Lock, Privacy Mode Prefs, Local Encrypted Backup/Export, Aggregator Connections, Theme |

### 2.2 Application Shell & Responsive Layout

```
Desktop (≥ 1024px) — Max content width: 1440px, centered
┌──────────────┬───────────────────────────────────────────────────────────────┐
│  FIN  [🔒]   │ Overview       [Household | Alex | Sam]  ● 4m ago  👁  +     │ ← 56px Sticky Top Bar
├──────────────┼───────────────────────────────────────────────────────────────┤
│ ◉ Overview   │  [Optional: 1-line Action Needed Banner]                      │
│ ▢ Accounts   │                                                               │
│ ◔ Portfolio  │  ┌────────────────────────────────┐  ┌─────────────────────┐  │
│ ≡ Txns  (12) │  │ Hero Net Worth + Area Chart    │  │ Balance Sheet Card  │  │
│ ⇄ Cashflow   │  │ (8 cols)                       │  │ (4 cols)            │  │
│              │  └────────────────────────────────┘  └─────────────────────┘  │
│ ──────────── │                                                               │
│ 👥 Household │  ┌──────────────────────────┐  ┌───────────────────────────┐  │
│ ⚙ Settings   │  │ Portfolio Pulse (6 cols) │  │ MTD Cashflow (6 cols)     │  │
│              │  └──────────────────────────┘  └───────────────────────────┘  │
│ [Vault: OK]  │                                                               │
└──────────────┴───────────────────────────────────────────────────────────────┘
 232px Sidebar    Fluid Main Canvas (24px outer padding, 20px grid gap)
 (64px collapsed)
```

#### Responsive Breakpoints

| Breakpoint | Width | Navigation Pattern | Grid Layout | Key Adaptations |
| :--- | :--- | :--- | :--- | :--- |
| **`sm` (Mobile)** | `< 768px` | Bottom Tab Bar (5 primary items) + compact Top Bar (Scope dropdown + Privacy + Sync dot) | 1-column stack (`16px` padding, `12px` gap) | Holdings & Transactions switch to structured 2-line mobile list cards; drawers become full-height bottom sheets. |
| **`md` (Tablet)** | `768px – 1023px` | Collapsible `64px` Icon Rail (expands on hover/toggle) | 2-column / 8-col responsive grid (`20px` padding) | Hero chart full-width; secondary cards side-by-side; tables allow pinned first column with horizontal scroll. |
| **`lg` (Desktop)** | `1024px – 1279px` | Persistent `224px` Sidebar (collapsible to `64px`) | 12-column grid (`24px` padding, `20px` gap) | Full multi-card command center; right-hand slide-over detail drawers (`420px` wide). |
| **`xl` / `2xl`** | `≥ 1280px` | Persistent `232px` Sidebar | 12-column grid capped at `1440px` max content width | Generous breathing room; tables show full metric columns without truncation. |

---

## 3. Data Visualization Specification

All charts should support responsive resizing, keyboard summary access (`aria-label` + toggleable accessible data table), light/dark semantic tokens, and Privacy Mode masking.

### 3.1 Net Worth Over Time (Overview Hero)
- **Chart Type:** Smooth-step or monotonic Area/Line chart (`stroke-width: 2px`, subtle vertical gradient fill from `14%` opacity to `0%`).
- **Time Range Selector:** Segmented pills `1M` · `3M` · `YTD` · `1Y` · `ALL` (top-right of card).
- **Series Modes:**
  - *Default:* Single **Net Worth** line (brand indigo/emerald depending on theme; neutral high-contrast line so the trend itself—not a giant red/green fill—guides reading, with explicit color-coded delta pill next to the KPI).
  - *Optional Toggle (`Show Assets & Debt`):* Adds thin dashed Assets line (`chart-2`) and Liabilities area below/muted (`chart-debt`) with a single shared dollar Y-axis.
- **Interaction:**
  - Hovering/scrubbing renders a `1px` dashed vertical crosshair and live active dot.
  - **Scrubbing updates the Hero KPI figure, date stamp, and period delta directly in place** (eliminating bulky floating tooltip boxes that obscure the curve).
- **Stale Data Honesty:** If the latest point relies on stale/disconnected accounts, render the final interval segment with a `4 4` dash pattern and show a subtle legend note: *"Includes last known balance for 1 stale account."*
- **Axis Hygiene:** Max 4 horizontal gridlines (`1px dashed`, `border-subtle`), right-aligned compact Y-axis ticks (`$750k`, `$800k`, `$850k`), max 5–6 X-axis date ticks.

### 3.2 Asset Allocation (Portfolio)
- **Dual-Lens Segmented Toggle:**
  1. **By Account Wrapper:** `Taxable Brokerage` (Robinhood, Schwab, Vanguard), `Retirement` (IRA / 401k), `529 Education` (my529), `HSA` (HealthEquity), `Cash & Banking` (SFCU, Robinhood Bank, Chase).
  2. **By Asset Class:** `US Equities`, `Intl Equities`, `Fixed Income / Bonds`, `Cash & Equivalents`, `Crypto`, `Other / Unclassified`.
- **Chart Type:** Interactive **Donut Chart** (`innerRadius: 68%`, `outerRadius: 92%`, `2px` slice gap) paired with a right-aligned **Ranked Legend Table** (columns: Color swatch + Name, `%`, Dollar Value, optional Target vs. Actual delta).
  - **Clutter Cap:** Display top **6 slices**; group smaller slices into `Other` (expandable on click).
  - **Center Readout:** Shows Total Invested Value + label by default; dynamically updates to hovered slice's Name, `%`, and Dollar Value on hover.
  - **Cross-Filtering:** Clicking a slice or legend row pins it as an active filter for the Holdings Table below.
- **Alternative View Toggle:** Compact **Treemap** toggle for users who want to inspect individual holdings by visual weight inside asset classes.

### 3.3 Holdings Performance & Table (Portfolio)
- **Grouping Modes:** `Merged by Ticker` (aggregates e.g. `VTI` across Schwab + Vanguard into one expandable parent row showing sub-account rows underneath) | `By Account` | `By Institution`.
- **Columns & Formatting:**
  - `Asset`: Bold ticker in monospace (`VTI`) + truncated security name below + subtle asset-class tag.
  - `Account / Owner`: Institution icon + account name + ownership pill (`Alex` / `Sam` / `Joint 50%`).
  - `Price & 1D`: Current price + compact semantic badge (`▲ +0.84%`).
  - `Market Value`: Right-aligned bold `tabular-nums`, with portfolio weight `%` muted underneath.
  - `Total Gain/Loss`: Semantic gain/loss color with sign & percentage (`+$14,210` / `+18.4%`), or `—` with tooltip *"Cost basis unavailable from sync"* when missing (never fabricate `$0` cost basis!).
  - `Freshness`: Subtle indicator if price/position is from a manual snapshot (e.g., my529).

### 3.4 Monthly Cashflow & Spending Trends (Cashflow)
- **View 1 — Category Spending vs. Baseline (Default):**
  - Clean horizontal bar chart sorted by spend descending (top 8 categories + `Other`).
  - Each bar renders a crisp vertical **3-Month Average Marker (`2px` tick)** so users immediately perceive whether a category is over or under norm without chart clutter.
  - Right-aligned value + variance label (`$940 · +18% vs avg`).
- **View 2 — Cashflow Flow (Sankey):**
  - Left column: Income sources (Paycheck, Dividends/Interest, Other).
  - Center node: Total Monthly Inflow.
  - Right column: Grouped Outflows (**Fixed/Essential**, **Discretionary**, **Savings & Investing** [explicitly includes 529, HSA, IRA, Brokerage contributions], **Unallocated Net Cash**).
  - Hovering any flow highlights its full path and dims unrelated paths to `25%` opacity.
- **View 3 — Monthly Trend (6M / 12M):**
  - Paired vertical bars per month: **Income** (muted teal/emerald) and **Expenses** (neutral slate/coral), with a clean **Net Cashflow / Savings Rate** dot-line or compact summary row underneath each month.

### 3.5 Chart States (Empty, Loading, Privacy)
- **Loading:** Structure-matched muted shimmer skeleton (preserves exact card height to prevent CLS layout shift).
- **Empty State:** Calm illustration/line silhouette + single sentence explaining what will appear + primary CTA (e.g., *"Connect an investment account or upload a CSV to see your asset allocation."*).
- **Privacy Mode on Charts:**
  - *Standard Privacy Mode:* Masks Y-axis dollar labels (`$•••`), center donut totals, and hover dollar readouts while keeping `%` labels and visual curve shapes intact.
  - *Strict Privacy Mode (opt-in):* Applies `filter: blur(10px)` to the entire chart canvas with an centered subtle `Privacy Mode Active` chip.

---

## 4. Visual Design Tokens

All tokens are defined as semantic CSS custom properties so `@frontend` can map them directly to Tailwind v4 `@theme` / CSS variables.

### 4.1 Color Tokens (Light & Dark Themes)

All text-on-surface pairs meet **WCAG 2.1 AA (≥ 4.5:1 for body text, ≥ 3:1 for large numbers, icons, and chart strokes)**.

#### Surface, Border & Text Tokens

| Token | Light Theme | Dark Theme | Usage |
| :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#F8F9FA` | `#0B0E14` | App background canvas (calm off-white / obsidian) |
| `--bg-surface` | `#FFFFFF` | `#121620` | Primary cards, sidebars, drawers |
| `--bg-surface-subtle` | `#F1F3F5` | `#1A202E` | Table headers, secondary pills, hover surfaces |
| `--bg-surface-elevated` | `#FFFFFF` | `#1E2536` | Popovers, modals, dropdowns |
| `--border-subtle` | `#E6E8EC` | `#232A3B` | Card hairlines, table dividers, chart gridlines |
| `--border-strong` | `#CFD4DC` | `#343E54` | Input borders, focused cards, segmented control tracks |
| `--text-primary` | `#111827` | `#F3F5F8` | Primary headings, hero KPIs, active nav items |
| `--text-secondary` | `#4B5563` | `#9CA3B5` | Labels, subtext, timestamps, table secondary info |
| `--text-muted` | `#6B7280` | `#747E94` | Placeholders, disabled labels, axis ticks (≥ 4.5:1 on surface) |
| `--brand-primary` | `#2563EB` | `#4F8BFF` | Primary CTAs, active tabs, focus rings |
| `--brand-primary-hover` | `#1D4ED8` | `#6BA0FF` | Primary button hover |
| `--brand-subtle` | `#EFF6FF` | `#172542` | Active nav background, selected row tint |

#### Financial Semantic Tokens (Gain / Loss / Neutral / Status)

| Token | Light Theme (FG / BG) | Dark Theme (FG / BG) | Usage & Accessibility Pairing |
| :--- | :--- | :--- | :--- |
| `--fin-gain` | `#047857` / `#ECFDF5` | `#34D399` / `#0D2B23` | Positive returns, net worth increase, savings surplus (pair with `▲` / `+`) |
| `--fin-loss` | `#BE123C` / `#FFF1F2` | `#FB7185` / `#33141E` | Negative returns, net worth decrease, overspend alert (pair with `▼` / `−`) |
| `--fin-neutral` | `#475569` / `#F1F5F9` | `#94A3B8` / `#1E2636` | Flat change (`0.00%`), internal transfers (`⇄`), excluded rows |
| `--status-fresh` | `#059669` / `#ECFDF5` | `#34D399` / `#0D2B23` | Synced `< 6h`, vault healthy |
| `--status-stale` | `#B45309` / `#FFFBEB` | `#FBBF24` / `#2E220D` | Stale `> 24h`, MFA re-auth needed, manual reminder due |
| `--status-error` | `#DC2626` / `#FEF2F2` | `#F87171` / `#331515` | Sync failed, disconnected institution, validation error |
| `--status-pending` | `#1D4ED8` / `#EFF6FF` | `#60A5FA` / `#14233F` | Pending transactions, sync in progress |

#### Couple / Household Scope Tokens
*Deliberately avoids emerald/crimson so partner badges never collide with gain/loss semantics.*

| Token | Light Theme (FG / BG) | Dark Theme (FG / BG) | Usage |
| :--- | :--- | :--- | :--- |
| `--scope-household` | `#4338CA` / `#EEF2FF` | `#818CF8` / `#1D1E42` | Combined Household scope & Joint badges |
| `--scope-partner-a` | `#0369A1` / `#F0F9FF` | `#38BDF8` / `#0F273B` | Partner A ("Mine") avatar, pills, scope indicator |
| `--scope-partner-b` | `#7E22CE` / `#FAF5FF` | `#C084FC` / `#2B173D` | Partner B avatar, pills, scope indicator |

#### Categorical Chart Palette (Colorblind-Distinguishable)
1. `--chart-1`: `#2563EB` (Light) / `#60A5FA` (Dark) — US Equities / Taxable Brokerage
2. `--chart-2`: `#0D9488` (Light) / `#2DD4BF` (Dark) — Cash & Banking / Income
3. `--chart-3`: `#7C3AED` (Light) / `#A78BFA` (Dark) — Retirement / IRA
4. `--chart-4`: `#D97706` (Light) / `#FBBF24` (Dark) — 529 Education / Crypto
5. `--chart-5`: `#0284C7` (Light) / `#38BDF8` (Dark) — HSA (HealthEquity) / Bonds
6. `--chart-6`: `#DB2777` (Light) / `#F472B6` (Dark) — Intl Equities / Discretionary
7. `--chart-other`: `#64748B` (Light) / `#94A3B8` (Dark) — Other / Unclassified
8. `--chart-debt`: `#E11D48` (Light) / `#FB7185` (Dark) — Credit Cards & Liabilities

---

### 4.2 Typography & Asset Security Tokens

- **Primary UI Font:** Self-hosted `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif` (zero external font CDN requests under strict CSP)
- **Monospace / Ticker Font:** Self-hosted `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace`
- **Institution Icons:** Bundled local SVG marks or deterministic colored monogram badges (zero remote bank-logo hotlinking)
- **Mandatory Numeric Rule:** All currency values, percentages, dates in tables, and share counts MUST apply `font-variant-numeric: tabular-nums lining-nums`.

| Role | Size / Line-Height | Weight | Tracking | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `display-kpi` | `36px / 42px` (`2.25rem`) | `600` (Semibold) | `-0.025em` | Hero Net Worth figure |
| `stat-kpi` | `24px / 30px` (`1.5rem`) | `600` | `-0.02em` | Secondary card totals (Portfolio, Cashflow, Account Groups) |
| `page-title` | `20px / 28px` (`1.25rem`) | `600` | `-0.015em` | Top bar view title |
| `card-title` | `15px / 22px` (`0.9375rem`) | `600` | `-0.01em` | Card headers, drawer titles |
| `body` | `14px / 20px` (`0.875rem`) | `400 / 500` | `0` | Ledger rows, institution names, general copy |
| `body-sm` | `13px / 18px` (`0.8125rem`) | `400 / 500` | `0` | Table metadata, secondary descriptions, tooltips |
| `caption` | `12px / 16px` (`0.75rem`) | `500` | `+0.01em` | Axis ticks, timestamps, pill badges |
| `overline` | `11px / 14px` (`0.6875rem`) | `600` | `+0.06em` | Uppercase section headers (`ASSETS`, `LIABILITIES`) |

---

### 4.3 Spacing, Radii, Elevation & Motion

- **Spacing Scale:** `4px` base unit (`4`, `8`, `12`, `16`, `20`, `24`, `32`, `40`, `48`).
  - Card internal padding: `20px` (`16px` on mobile).
  - Grid gap between cards: `20px` (`12px` on mobile).
  - Table row height: `44px` compact / `52px` comfortable (default for transactions & holdings).
- **Border Radius:**
  - `--radius-sm`: `6px` (inputs, small pills, icon buttons)
  - `--radius-md`: `10px` (standard buttons, dropdown items, inline alerts)
  - `--radius-lg`: `14px` (cards, modals, drawers)
  - `--radius-full`: `9999px` (status dots, avatars, scope segmented control)
- **Elevation (Restrained):**
  - Default cards use `1px solid var(--border-subtle)` + zero or ultra-subtle shadow (`0 1px 2px rgba(16, 24, 40, 0.04)` in light mode; border-only in dark mode).
  - Floating popovers / drawers: `0 12px 32px rgba(0, 0, 0, 0.12)` (light) / `0 12px 32px rgba(0, 0, 0, 0.45)` (dark).
- **Motion:**
  - Standard micro-interaction: `150ms cubic-bezier(0.2, 0, 0, 1)` (hover, tab switch, privacy blur toggle).
  - Drawer / modal transition: `220ms cubic-bezier(0.16, 1, 0.3, 1)`.
  - Honor `@media (prefers-reduced-motion: reduce)` by disabling slide/chart entrance animations.

---

## 5. Core Component Specifications

### 5.1 `<SensitiveValue>` (Privacy Blur / Masking Component)
Every dollar amount, share count, and account mask renders through a single shared component:
- **Normal State:** Renders formatted `tabular-nums` value (e.g., `$842,650`, with optional hover tooltip for exact cents `$842,650.42`).
- **Privacy Mode Active:**
  - Replaces DOM text with fixed-width bullets (`$•••,•••` or `••••`) **OR** applies `filter: blur(7px); user-select: none;` (prefer **text replacement** in DOM so clipboard copies, inspect-element, and screen readers cannot leak real balances).
  - Sets `aria-label="Hidden amount"` and `data-privacy="masked"`.
  - Smooth `150ms` opacity crossfade when toggling via header button or `⌘⇧P` / `Ctrl+Shift+P`.

### 5.2 Household Scope Switcher & Joint Account Chip
- **Segmented Control (`Household` | `Mine` | `Partner`):**
  - Height `34px`, pill container (`--bg-surface-subtle`), active segment elevated pill with crisp shadow and scope-colored dot.
  - Keyboard accessible (`role="radiogroup"`, arrow-key navigation).
- **Joint Badge (`Household` View):**
  - Joint (`shared`) accounts appear exclusively in `Household` view (excluded from `Mine` and `Partner` individual views to avoid split clutter and double-counting).
  - Appearance: `11px` pill (`--scope-household`), copy `Joint`.
  - Hover/focus tooltip: *"Shared household account. Shown in Combined Household view and excluded from individual Mine/Partner views."*

### 5.3 Institution Health Badge & Sync Pill
- Standardized 5-state pill used consistently in Header, Overview, Accounts, and Drawers:
  - `fresh`: Green dot + `Synced 4m ago`
  - `syncing`: Animated spinner dot + `Syncing…`
  - `stale`: Amber dot + `Stale · 3d ago`
  - `mfa_required`: Amber warning icon + `Reconnect` (clickable button state)
  - `error`: Coral/red dot + `Sync Error`
  - `manual`: Neutral calendar/file icon + `Manual · Updated 12d ago` (switches to amber `Update Due` once reminder interval passes)

### 5.4 KPI Stat Card Anatomy
```
┌────────────────────────────────────────────────┐
│ NET WORTH  [Combined]        [1M][3M][YTD][1Y] │  ← Overline + Scope + Range
│ $842,650   ▲ +$18,420 (+2.23%)                 │  ← display-kpi + semantic delta pill
│                                                │
│   [ Interactive Area Chart — 220px height ]    │
│                                                │
│ ⓘ 7 live accounts · 1 manual (my529, 12d ago)  │  ← Provenance & trust footer
└────────────────────────────────────────────────┘
```

### 5.5 Focus, Keyboard & Accessibility Standards
- **Focus Ring:** `2px solid var(--brand-primary)` with `2px` offset on all interactive elements (`:focus-visible`).
- **Global Keyboard Shortcuts:**
  - `⌘⇧P` / `Ctrl+Shift+P` (and `Shift+P` outside text inputs): Toggle Privacy Mode
  - `⌘K` / `Ctrl+K`: Command Palette (jump to account, institution, transaction search, or switch Household scope)
  - `⌘⇧L` / `Ctrl+Shift+L`: Lock Local Vault immediately
  - Ledger shortcuts (`J`/`K`/`R`/`C`/`S`) active only when not inside a text input.
### 5.6 Form Controls, Amount Inputs & Multi-Currency Standards (`v0.6.0`)
- **High-Contrast Input Rule:** Every `<input>`, `<select>`, and `<textarea>` MUST explicitly set `color: var(--text-primary)` (`#111827` light / `#F3F5F8` dark) and `background-color: var(--bg-surface)` so typed values are never washed out by inherited secondary/muted text colors.
- **Amount Input Ergonomics:**
  - Default to whole-unit entry (no forced `.00` initial value; allow optional decimals when typed).
  - On focus, if the value is `"0"` or `"0.00"`, clear to `""` immediately so the user can type without backspacing; show `"0"` as `placeholder` (`color: var(--text-muted)`).
- **Multi-Currency Formatting:** `<SensitiveValue>` and account/portfolio formatters accept `currency` (ISO 4217, e.g., `USD`, `CAD`, `EUR`, `GBP`, `INR`, `JPY`) and render via `Intl.NumberFormat` respecting currency-specific minor/major conventions.
- **Custom Institution Monograms:** `InstitutionBadge` supports a `customName` prop for non-priority providers, deriving a deterministic 2-letter uppercase monogram and accessible high-contrast background color.

### 5.7 Best-in-Class Input & Control Standards (`v0.9.0`)
All interactive forms across the 10 views and modals must use shared, accessible primitives (`CurrencyInput`, `NumberInput`, `TextInput`, `Select`, `Button`, `SegmentedControl`, `FormField`/`Toast`):

| Primitive | Visual & Ergonomic Specification |
| :--- | :--- |
| **`CurrencyInput`** | • **Live Grouping:** Formats thousand separators `,` as the user types (`125000` → `125,000`) while preserving caret position.<br>• **Currency Prefix:** Left-aligned muted prefix symbol (`$`, `€`, `£`, `₹`, `¥`, etc.) derived from ISO currency code.<br>• **Precision:** Whole-unit default (decimals optional when `.` is typed; `.` blocked on 0-decimal currencies like `JPY`).<br>• **Focus & Paste:** Clears `"0"` / `"0.00"` to `""` on focus; strips currency symbols, whitespace, and commas cleanly on paste (`$12,500.50` → `12,500.50`).<br>• **Input Hygiene:** `inputMode="decimal"`, `tabular-nums`, `onWheel` blurred/disabled to prevent accidental scroll increments, optional `allowNegative`. |
| **`NumberInput` / `PercentInput`** | • `h-10`, `tabular-nums`, right-aligned or trailing unit suffix (`%`, `yrs`, `periods`).<br>• Focus-clears `"0"`, disables mouse-wheel accidental increment, enforces `min`/`max` bounds with clear inline feedback. |
| **`Select` (Dropdowns)** | • Consistent `h-10` height, `rounded-[10px]`, `1px solid var(--border-strong)`, `padding-right: 36px` with custom SVG chevron.<br>• High-contrast `var(--text-primary)` on `var(--bg-surface)` in both light and dark themes; `:focus-visible` `2px` brand ring; full keyboard navigation. |
| **`Button`** | • Unified variants: `primary` (`--brand-primary`, white text), `secondary` (`--bg-surface`, `--border-strong`), `ghost` (transparent, subtle hover), `danger` (`--status-error`).<br>• Tactile `active:scale-[0.98]`, `150ms` hover/focus transitions, and built-in `loading` spinner + `disabled` lock to prevent double-submits. |
| **`SegmentedControl`** | • Crisp pill track (`--bg-surface-subtle`, `p-1`, `rounded-full` or `rounded-[10px]`) with elevated active pill (`--bg-surface-elevated`, `--shadow-card`) for small enums (`Household \| Private`, `Individual \| Joint`, `Real \| Nominal`, `Fixed \| Non-Monthly \| Flexible`).<br>• `role="radiogroup"` / `aria-checked` keyboard support. |
| **`FormField` & Feedback** | • Consistent label (`12px` medium, `mb-1.5`), optional helper text, inline `role="alert"` error message (`--status-error`), passphrase visibility toggle on `VaultGate`, and subtle bottom-right toast confirmation on save/create/delete. |

### 5.8 Partner Avatars, Member Profiles & Account Owner Display (`v0.10.0`)
- **`<MemberAvatar>` Component:**
  - Renders an uploaded safe image (`avatar_data_url` — PNG/JPEG/WebP, `<= 512 KB`, zero SVG) with `object-cover rounded-full`, OR falls back to a crisp 1–2 letter uppercase monogram on the member's chosen `avatar_color` (`#2563EB`, `#0D9488`, `#7C3AED`, `#DB2777`, `#D97706`, `#059669`, `#4F46E5`, `#E11D48`) with high-contrast `#FFFFFF` initials.
  - Sizes: `xs` (`20px`, inline account badges), `sm` (`28px`, vault picker & header), `md` (`40px`, household member cards), `lg` (`64px`, profile editor).
- **Account Owner Clarity (`/accounts`):**
  - Individual accounts display `<MemberAvatar size="xs" />` + `owner_display_name` (e.g. `Alex`) in a subtle pill next to visibility/sync badges.
  - Joint (`shared`) accounts display overlapping partner `<MemberAvatar size="xs" />` stack (`-space-x-1.5` with `2px` `--bg-surface` ring) + `Joint · <Partner A> & <Partner B>`.
  - Optional Owner filter strip on `/accounts`: `All | <Partner A> | <Partner B> | Joint` for instant scoping.
- **Rich Member Profile Editor (`/household` Drawer/Modal):**
  - Self-editable profile (`SEC-26`): Display Name, Avatar Photo Upload (PNG/JPEG/WebP `<= 512 KB`, remove button) + Accent Color swatch picker, Birth Year (live computed age), Employment Status (`Employed`, `Self-Employed`, `Business Owner`, `Retired`, `Student`, `Other`), Employer, Job Title, Annual Compensation (`CurrencyInput` with live `,`), Target Retirement Age (`NumberInput`), and Notes.
