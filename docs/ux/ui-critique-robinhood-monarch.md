# Fin UI/UX Critique & First-Principles Redesign vs. Robinhood, Monarch & Gemini/Muse

> **Status:** Active Product Blueprint (v3.12.0)  
> **Core Mandate:** *Mobile-first, unified desktop parity — zero disjoint experiences, one calm consumer-fintech language.*

---

## 1. Benchmark Comparison

| Dimension | Robinhood | Monarch Money | Antigravity / Gemini / Muse | Fin (Before) | Fin Target (v3.12.0+) |
|---|---|---|---|---|---|
| **First Viewport / Hero** | Single massive number + 1 inline delta + pure curve | Clean Net Worth hero + calm glanceable cards | Open canvas + centered prompt, zero banner chrome | Hero competing with 3+ pill badges, header buttons, helper captions & sliders | One hero answer + 1 clean line + primary visual above the fold |
| **Chrome & Containers** | Flat surface contrast, zero shadows, generous whitespace | Soft 1px hairlines, modular flat cards | Borderless prose on canvas, drawers closed by default | Nested bordered boxes inside bordered boxes + multi-row segmented controls | Flat surfaces, single hairline dividers, progressive disclosure via `Options` / drawers |
| **Charts & Labels** | Pure continuous curve, hover/touch updates hero | Clean bars & readable full-width category rows | Minimal tables, zero noise | Truncated semi-circle gauge (`Allocation by Asset type`), unhelpful `Account type` gauge, dense sliders above Forecast chart | Full-width non-truncated allocation rows, remove `Account type` gauge, Wealthfront/Monarch Forecast chart front & center |
| **Truth & Consistency** | Single live quote drives hero, row & order ticket | Single cashflow/budget model across cards | Inline numbered `[1]` citations tied to real sources | Cashflow modeled 2 income streams while Taxes showed 1 W-2 silently; Advisor hit silent `TypeError` & stale dict keys | Shared `reconcile_income_sources()` helper surfaced on Cashflow, Taxes & Advisor whenever counts/totals diverge |
| **Advisor Conversation** | N/A | Calm contextual prompts | Open reading measure, inline `[1]` pills, quiet 1-line source footer, floating composer | Multi-line stacked citation chips, noisy actions, clipped mobile composer | Open canvas, collapsed single-line expandable sources (`4 sources · gemma4:e4b`), inline `[1]` popover, composer cleanly above tab bar |
| **Forecast / Modeling** | Simple horizon curve first | Goal trajectory graph first, sliders tucked neatly | Interactive scenario summary | 3 KPI boxes + full slider cockpit pushing the actual chart off-screen; flat hardcoded `7%` guess | Projection graph front & center; controls & milestones below in `Assumptions`; **10Y historical return weighted by current asset mix** |

---

## 2. Seven Standing Fin Product & UX Principles

1. **One Hero Answer Per Screen.** Every workspace opens with its primary answer (Net Worth on Overview, Projection Curve on Plan, Open Conversation on Advisor) — controls, disclaimers, and modeling tables never precede the value.
2. **Progressive Disclosure Over Permanent Cockpits.** Secondary controls (`Options`, `Assumptions`, `History`, `Tasks`, `Show Flow Diagram`) stay collapsed by default behind crisp single-word triggers on **both** mobile and desktop.
3. **Zero Truncated Financial Meaning.** Dollar amounts, percentages, and asset labels must never cut off inside tiny SVG cavities or narrow 2-column legends. Prefer full-width scannable rows (`Name` left, `$ · %` right) that wrap cleanly on `360px` phones.
4. **One Source of Truth Across Tabs.** Whenever two views describe the same money (Overview vs. Forecast Starting Net Worth; Cashflow Model income vs. Tax W-2/paystubs), they either compute from the exact same helper or explicitly surface a concise reconciliation banner with a 1-click fix CTA.
5. **Kill Redundant Views.** Remove widgets that add zero decision value (e.g., `Allocation by Account type`, which duplicates account grouping already visible on Accounts).
6. **Ground Models in Actual Holdings.** Default growth assumptions reflect the user's real current asset mix weighted by transparent, cited **10-year historical total returns** — never arbitrary flat constants.
7. **Mobile-First, Unified Desktop Parity.** Design for `390×844` thumb reach first, then scale spacing and reading width gracefully to `1280px+` without building disjoint mobile vs. desktop products.

---

## 3. Concrete Audit Findings Driving v3.12.0

| Area | Concrete Defect | Fix |
|---|---|---|
| `OverviewPage.tsx` & `PortfolioPage.tsx` | `Allocation by Account type` adds clutter without insight; `SemiCircleGauge` cuts off labels inside `viewBox="0 0 220 125"` and `grid-cols-2` legend | Remove `Allocation by Account type` completely; redesign `SemiCircleGauge` with spacious arc readout + full-width non-truncated proportional row list |
| `ForecastPage.tsx` | 3 KPI boxes + giant `Forecast Controls` slider card push the projection chart below the fold | Show Wealthfront/Monarch-style Hero + Net Worth Projection Graph **first**; move sliders, per-account overrides, 10Y return breakdown & milestones below under `Assumptions & Modeling` |
| `projection_service.py` | Hardcoded `DEFAULT_RETURN_BPS_BY_CLASS` (`700` bps flat) ignores actual asset distribution | Add `compute_10y_weighted_return()` using current live holdings/accounts weighted by cited 10Y historical benchmark returns (`VTI`/`VXUS`/`BND`/`SGOV`/`VNQ`/`BTC`) |
| `tax_service.py` & `flex_budget.py` | Cashflow Model can show 2 income streams while Tax Estimate only shows 1 W-2/paystub with zero reconciliation | Add shared `reconcile_income_sources()` helper surfaced cleanly on Tax, Cashflow & Advisor whenever stream counts or annualized totals diverge |
| `AdvisorChatPanel.tsx` | Citation pill wall (`1..6`) wraps across 4–5 rows below prose on mobile; actions scatter inconsistently | Replace pill wall with a quiet Antigravity/Gemini/Muse-style 1-line expandable `Sources (N)` footer + clean hairline `Copy · Regenerate` row + inline `[1]` popovers |
