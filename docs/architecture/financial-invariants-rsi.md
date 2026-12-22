# Fin First-Principles Financial Invariants & RSI Contract (`v3.17.0`)

Every financial bug discovered in Fin is treated through **Recursive Self-Improvement (RSI)** first principles: we do not merely patch symptoms — we encode the broken assumption as a permanent invariant enforced across four defense-in-depth layers.

## 1. The Four Defense-in-Depth Layers

1. **Layer 1 — Pure Runtime Invariants (`backend/app/services/finance_invariants.py`):**
   - Zero-DB-overhead mathematical checks executed directly on outputs of:
     - `compute_tax_estimate` (`validate_tax_estimate_invariants`)
     - `compute_cashflow_summary` & `_build_plan_cashflow_summary` (`validate_cashflow_summary_invariants`)
     - `simulate_forecast` (`validate_forecast_invariants`)
     - Paystub extraction & persistence sanity (`validate_paystub_sanity`)
   - Non-blocking in production: emits structured `logger.warning` events via `log_invariant_violations()` so user views never hard-crash while drift is immediately observable.

2. **Layer 2 — Deterministic 19-Check System Audit (`backend/app/services/finance_audit_service.py`):**
   - Exposed via `GET /api/v1/system/audit` (`run_first_principles_audit`) across four pillars: **Net Worth**, **Portfolio**, **Cashflow**, **Taxes**, **Forecast**, and **Goals**.
   - Turns every Layer 1 invariant plus cross-surface parity & metamorphic monotonicity checks into inspectable `pass` / `warn` / `fail` audit items with remediation guidance.

3. **Layer 3 — Synthetic Metamorphic & Property Regression Suite (`backend/tests/test_v3170_finance_invariants_rsi.py`):**
   - Exercises invariants across filing statuses (`single`, `mfj`, `non_us`), tax states (`CA`, `TX`), time horizons (`1m`, `3m`, `6m`, `12m`), scenarios (`low`, `typical`, `high`), DRIP toggles, and milestone transitions (`retirement`, `sabbatical`) using **100% synthetic data** (`SEC-01`).

4. **Layer 4 — Transparent UI Provenance & Coverage Gating:**
   - Users see exact data lineage (`W-2 / YTD`, `Plan`, `Tax Income Breakdown`, `Excluded / Superseded`, `Expense history starts ...`, `DRIP off`, `W-2 income off`, `MAXED` IRS caps) and are prevented from selecting sparse/uncovered date ranges or durations.

## 2. Canonical 19 Audit Checks

| # | Check ID | Pillar | Invariant / Property Verified |
|---|---|---|---|
| 1 | `nw_cross_surface_parity` | Net Worth | `summary == realtime == history[-1] == timeseries[-1] == breakdown` |
| 2 | `nw_accounting_identity` | Net Worth | `assets - liabilities == net_worth` on all 5 surfaces |
| 3 | `nw_cliff_stability` | Net Worth | Zero unexplained `>=15%` (`>$10k`) asset drops or `>=50%` liability spikes |
| 4 | `nw_no_zeroed_investment_accounts` | Net Worth | Active investment/retirement/529/HSA accounts with holdings have non-zero balance |
| 5 | `portfolio_allocation_conservation` | Portfolio | Asset & account-type allocation bps sum strictly to `10000 ± 5` |
| 6 | `portfolio_account_coverage` | Portfolio | Zero active investment accounts silently dropped from classification |
| 7 | `portfolio_holdings_vs_balance_coherence` | Portfolio | Holdings sum does not exceed `1.15×` account balance |
| 8–13 | *(existing check `7b` + Cashflow & Goals checks)* | Portfolio / Cashflow / Goals | Preserved from `v2.24.0` baseline (no breaking changes) |
| 14 | `tax_accounting_identities` | Tax | `gross >= agi >= taxable >= 0`, `total == fed + state`, `due == total - withheld`, breakdown sum parity, IRS limit math (`401(k)`, `415(c)`, `HSA`) |
| 15 | `tax_paystub_sanity` | Tax | No hours-as-gross (`<$500` gross with `>$500` withheld), `gross >= fed + state`, `gross >= 401k + hsa`, valid pay periods |
| 16 | `cashflow_accounting_and_scaling` | Cashflow | `income - expense == net`, non-negative totals, `period_start <= period_end`, exact `3×` W-2/plan duration scaling |
| 17 | `cashflow_coverage_integrity` | Cashflow | Selected month does not precede `data_coverage.earliest_valid_month` |
| 18 | `forecast_scenario_and_drip_monotonicity` | Forecast | `Low <= Typical <= High` (strict `<` when savings > 0) and `DRIP Off <= DRIP On` (strict `<` when NW > 0 & yield > 0) |
| 19 | `forecast_milestone_w2_shutoff` | Forecast | Household `retirement` forces `w2_income_factor_bps == 0` after `target_year`; `sabbatical` pauses during `target_year`; `real <= nominal` when inflation > 0 |

## 3. Standing RSI Loop Rule

Whenever any numerical, parsing, reconciliation, or modeling bug is reported:
1. **Fix the root cause** (never patch only the UI display).
2. **Encode the invariant** in `finance_invariants.py` and surface it in `finance_audit_service.py` (with clear remediation).
3. **Add a synthetic adversarial test** reproducing the exact failure class (e.g., `$80` hours-as-gross, duplicate `VOO` keys, flat-spread scenarios, partial boundary months).
4. **Verify via `@qa` + `gitleaks`** before releasing.
