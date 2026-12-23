"""Strictly local-only, read-only 5-pillar Financial Health & Advisor engine (v0.12.0)."""

from __future__ import annotations

from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AccountLiabilityDetail, AdvisorDismissal, DocumentNote, PaystubSnapshot, Transaction, User, VaultDocument
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt
from app.services.budget_service import get_flex_budget
from app.services.cashflow_service import get_cashflow_model
from app.services.portfolio_math import compute_net_worth_summary, compute_portfolio
from app.services.projection_service import simulate_forecast
from app.services.tax_service import compute_tax_estimate

ADVISOR_DISCLAIMER = "Educational decision-support only; not licensed financial, tax, or legal advice."


def _fmt_usd(minor: int) -> str:
    sign = "-" if minor < 0 else ""
    dollars = abs(minor) // 100
    return f"{sign}${dollars:,}"


def _pillar_status(score: int, max_score: int = 20) -> str:
    ratio = score / max(1, max_score)
    if ratio >= 0.75:
        return "strong"
    if ratio >= 0.50:
        return "fair"
    return "needs_attention"


def generate_recommendations(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    include_dismissed: bool = False,
) -> dict[str, Any]:
    """Evaluate local SQLCipher vault state across 5 Health Pillars and generate quantified advice."""
    from app.services.read_cache import cached_call

    return cached_call(
        "advisor_recommendations",
        ctx,
        scope,
        (id(db.get_bind()), include_dismissed),
        lambda: _generate_recommendations_uncached(db, ctx, scope, include_dismissed=include_dismissed),
    )


def _generate_recommendations_uncached(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    *,
    include_dismissed: bool = False,
) -> dict[str, Any]:
    """Evaluate local SQLCipher vault state across 5 Health Pillars and generate quantified advice."""
    dismissed_ids = set(
        db.scalars(
            select(AdvisorDismissal.rec_id).where(
                and_(AdvisorDismissal.household_id == ctx.household_id, AdvisorDismissal.user_id == ctx.user_id)
            )
        )
    )

    recs: list[dict[str, Any]] = []
    year = date.today().year
    month_str = date.today().strftime("%Y-%m")

    # --- Pillar 1: Portfolio & Concentration ---
    port_summary, holdings = compute_portfolio(db, ctx, scope)
    nw_summary = compute_net_worth_summary(db, ctx, scope)
    total_port_minor = port_summary["total_value_minor"]
    port_score = 20

    if total_port_minor > 0 and holdings:
        top_h = holdings[0]
        if (top_h["market_value_minor"] * 10000 // total_port_minor) > 3500:
            port_score -= 5
            pct = (top_h["market_value_minor"] * 100) // total_port_minor
            recs.append(
                {
                    "id": f"portfolio-concentration-{top_h['symbol'].lower()}",
                    "pillar": "portfolio",
                    "severity": "medium",
                    "title": f"High Single-Position Concentration in {top_h['symbol']}",
                    "rationale": f"{top_h['symbol']} represents {pct}% ({_fmt_usd(top_h['market_value_minor'])}) of your tracked holdings.",
                    "impact_estimate": "Diversifying reduces single-asset drawdown risk",
                    "action_label": "Review Portfolio",
                    "action_url": "/portfolio",
                }
            )

    if port_summary.get("has_stale_quotes"):
        port_score -= 3
        recs.append(
            {
                "id": "portfolio-stale-quotes",
                "pillar": "portfolio",
                "severity": "low",
                "title": "Refresh Stale Portfolio Market Quotes",
                "rationale": "One or more holdings are valued using cached prices marked stale.",
                "impact_estimate": "Keep unrealized gain/loss & net worth current",
                "action_label": "Refresh Prices",
                "action_url": "/portfolio",
            }
        )

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    cash_minor = sum(
        a.current_balance_minor
        for a in accounts
        if a.account_class == "depository" and not a.is_liability and (a.currency or "USD") == "USD"
    )
    if nw_summary["assets_minor"] > 500_000 and (cash_minor * 10000 // max(1, nw_summary["assets_minor"])) > 2500:
        port_score -= 2
        recs.append(
            {
                "id": "portfolio-cash-drag",
                "pillar": "portfolio",
                "severity": "medium",
                "title": "Evaluate Excess Cash Allocation",
                "rationale": f"Depository cash ({_fmt_usd(cash_minor)}) exceeds 25% of total USD assets ({_fmt_usd(nw_summary['assets_minor'])}).",
                "impact_estimate": "Deploying surplus above emergency fund may improve long-term growth",
                "action_label": "Review Portfolio",
                "action_url": "/portfolio",
            }
        )

    if total_port_minor == 0 and nw_summary["assets_minor"] > 0:
        port_score -= 4

    port_score = max(0, min(20, port_score))
    port_metric = "Well diversified" if port_score >= 16 else ("Needs attention" if port_score < 12 else "Moderate concentration")

    # --- Pillar 2: Tax Optimization (Multi-State & All Filers) ---
    tax_est = compute_tax_estimate(db, ctx, year, scope=scope)
    state_code = str(tax_est.get("state_code") or "CA")
    state_name = str(tax_est.get("state_name") or "California")
    state_agency = str(tax_est.get("state_agency") or "CA FTB")
    filing_short = str(tax_est.get("filing_status_short") or "MFJ")
    is_non_us = tax_est.get("tax_regime") == "non_us"
    has_state_tax = tax_est.get("state_tax_type") not in ("none", None) and not is_non_us
    tax_label = "Non-US" if is_non_us else (f"{state_code} {filing_short}" if state_code != "NONE" else f"Fed {filing_short}")
    agency_label = "IRS" if not has_state_tax else f"IRS / {state_agency}"

    stubs = list(
        db.scalars(
            select(PaystubSnapshot).where(
                and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == year)
            )
        )
    )
    if is_non_us:
        tax_score = 18
        tax_metric = "Non-US / exempt profile"
    elif tax_est.get("status") == "needs_setup":
        tax_score = 10
        tax_metric = f"Add paystub ({tax_label})"
        jurisdiction_phrase = "Federal" if not has_state_tax else f"Federal + {state_name}"
        recs.append(
            {
                "id": f"tax-setup-paystub-{year}",
                "pillar": "tax",
                "severity": "low",
                "title": f"Add Paystub or W-2 to Estimate {tax_label} Taxes",
                "rationale": "No YTD paystubs or income have been entered yet for this tax year.",
                "impact_estimate": f"Unlock {jurisdiction_phrase} quarterly tax & safe-harbor estimates",
                "action_label": "Open Tax Estimator",
                "action_url": "/tax",
            }
        )
    elif tax_est["safe_harbor_gap_minor"] > 0:
        tax_score = 11
        tax_metric = f"Gap {_fmt_usd(tax_est['safe_harbor_gap_minor'])}"
        recs.append(
            {
                "id": f"tax-safe-harbor-{year}",
                "pillar": "tax",
                "severity": "high",
                "title": f"Close {year} {tax_label} Safe-Harbor Tax Gap",
                "rationale": f"Projected withholding trails safe-harbor target by {_fmt_usd(tax_est['safe_harbor_gap_minor'])} (Total Est. Liability: {_fmt_usd(tax_est['total_liability_minor'])}).",
                "impact_estimate": f"Avoid {agency_label} underpayment penalties via W-4 adjustment or Q1–Q4 payments",
                "action_label": "Open Tax Estimator",
                "action_url": "/tax",
            }
        )
    else:
        from app.services.tax_service import compute_actionable_tax_advantaged_room

        tax_room = compute_actionable_tax_advantaged_room(tax_est)
        has_401k_or_hsa = any((s.ytd_pretax_401k_minor > 0 or s.ytd_pretax_hsa_minor > 0) for s in stubs)
        if tax_room["all_eligible_maxed"]:
            tax_score = 20
            tax_metric = "Tax-advantaged maxed"
        else:
            tax_score = 20 if has_401k_or_hsa else 17
            tax_metric = f"{tax_label} on track"

        rem_room = int(tax_room["total_actionable_remaining_minor"])
        if rem_room >= 50_000:
            room_buckets: list[str] = []
            if int(tax_room["ee_401k_remaining_minor"]) > 0:
                room_buckets.append("401(k)")
            if int(tax_room["mega_backdoor_remaining_minor"]) > 0:
                room_buckets.append("Mega Backdoor")
            if int(tax_room["hsa_remaining_minor"]) > 0:
                room_buckets.append("HSA")
            b_str = " / ".join(room_buckets) if room_buckets else "tax-advantaged"
            recs.append(
                {
                    "id": f"tax-advantaged-room-{year}",
                    "pillar": "tax",
                    "severity": "medium",
                    "title": f"Fill {_fmt_usd(rem_room)} Remaining {b_str} Room",
                    "rationale": f"You have {_fmt_usd(rem_room)} in actionable {b_str} contribution room remaining for {year}.",
                    "impact_estimate": f"Shelter {_fmt_usd(rem_room)} from current-year taxes & boost compounding",
                    "action_label": "Open Tax Estimator",
                    "action_url": "/tax",
                }
            )

    if tax_est.get("hsa_state_nonconforming") and stubs and any(s.ytd_pretax_hsa_minor > 0 for s in stubs):
        recs.append(
            {
                "id": f"tax-{state_code.lower()}-hsa-nonconformity-{year}",
                "pillar": "tax",
                "severity": "low",
                "title": f"Remember {state_name} HSA State Non-Conformity",
                "rationale": f"{state_name} taxes HSA contributions and earnings at the state level even though they are federal pre-tax.",
                "impact_estimate": f"Already accounted for in your {tax_label} estimator",
                "action_label": "Open Tax Estimator",
                "action_url": "/tax",
            }
        )

    # Plaid Liabilities insights (overdue bills, high-APR revolving debt, mortgage interest deduction)
    scoped_accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    scoped_acc_map = {a.id: a for a in scoped_accs}
    if scoped_acc_map:
        liab_details = list(
            db.scalars(
                select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id.in_(list(scoped_acc_map.keys())))
            )
        )
        for liab in liab_details:
            acc = scoped_acc_map[liab.account_id]
            if liab.is_overdue:
                recs.append(
                    {
                        "id": f"liab-overdue-{acc.id}",
                        "pillar": "cashflow",
                        "severity": "high",
                        "title": f"Overdue Payment on {acc.name}",
                        "rationale": f"Plaid reports {acc.name} is past due (min payment {_fmt_usd(int(liab.minimum_payment_minor or 0))}).",
                        "impact_estimate": "Pay immediately to avoid late fees and credit score impact",
                        "action_label": "View Accounts",
                        "action_url": "/accounts",
                    }
                )
            elif liab.liability_type == "credit" and (liab.apr_bps or 0) >= 1800 and acc.current_balance_minor > 0:
                recs.append(
                    {
                        "id": f"liab-high-apr-{acc.id}",
                        "pillar": "cashflow",
                        "severity": "medium",
                        "title": f"High {(liab.apr_bps or 0) / 100:.2f}% APR on {acc.name}",
                        "rationale": f"Carrying {_fmt_usd(abs(acc.current_balance_minor))} at {(liab.apr_bps or 0) / 100:.2f}% APR erodes net worth compounding.",
                        "impact_estimate": "Pay statement balance in full before due date to eliminate interest",
                        "action_label": "View Accounts",
                        "action_url": "/accounts",
                    }
                )
            elif liab.liability_type == "mortgage" and (liab.ytd_interest_paid_minor or 0) > 0:
                recs.append(
                    {
                        "id": f"tax-mortgage-interest-{acc.id}",
                        "pillar": "tax",
                        "severity": "low",
                        "title": f"Mortgage Interest Paid YTD: {_fmt_usd(int(liab.ytd_interest_paid_minor or 0))}",
                        "rationale": f"{acc.name} has {_fmt_usd(int(liab.ytd_interest_paid_minor or 0))} in YTD mortgage interest (compare itemized vs. standard deduction).",
                        "impact_estimate": "Factor into Schedule A / state itemized deduction check",
                        "action_label": "Open Tax Estimator",
                        "action_url": "/tax",
                    }
                )

    # --- Pillar 3: Cashflow, Savings Rate & Emergency Fund ---
    cf = get_cashflow_model(db, ctx, scope=scope)
    cf_sum = cf["summary"]
    monthly_inc = int(cf_sum["monthly_income_minor"])
    savings_rate_bps = int(cf_sum["savings_rate_typical_bps"])
    monthly_outflow = (
        int(cf_sum["monthly_fixed_minor"])
        + int(cf_sum["monthly_everyday_typical_minor"])
        + int(cf_sum["monthly_sporadic_minor"])
    )

    if monthly_inc <= 0:
        savings_score = 10
        savings_metric = "Configure Cashflow"
    elif savings_rate_bps >= 3000:
        savings_score = 20
        savings_metric = f"{savings_rate_bps / 100:.1f}% of income"
    elif savings_rate_bps >= 2000:
        savings_score = 17
        savings_metric = f"{savings_rate_bps / 100:.1f}% of income"
    elif savings_rate_bps >= 1000:
        savings_score = 13
        savings_metric = f"{savings_rate_bps / 100:.1f}% of income"
    elif savings_rate_bps > 0:
        savings_score = 8
        savings_metric = f"{savings_rate_bps / 100:.1f}% of income"
    else:
        savings_score = 4
        savings_metric = "Negative cashflow"

    if monthly_inc > 0 and savings_rate_bps >= 2000:
        annual_save = int(cf_sum["projected_monthly_savings_typical_minor"]) * 12
        recs.append(
            {
                "id": "cashflow-strong-savings-rate",
                "pillar": "cashflow",
                "severity": "low",
                "title": f"Strong {savings_rate_bps / 100:.1f}% Savings Rate ({_fmt_usd(annual_save)}/yr)",
                "rationale": f"Your modeled cashflow saves {_fmt_usd(cf_sum['projected_monthly_savings_typical_minor'])}/mo after fixed, everyday, and sporadic reserves.",
                "impact_estimate": "Feeds directly into your Net Worth Forecast compounding",
                "action_label": "View Cashflow",
                "action_url": "/cashflow",
            }
        )
    elif monthly_inc == 0:
        recs.append(
            {
                "id": "cashflow-setup-model",
                "pillar": "cashflow",
                "severity": "medium",
                "title": "Set Up Your Cashflow Modeler",
                "rationale": "Add W-2 income streams, fixed bills, everyday range, and sporadic buckets to power your forecast.",
                "impact_estimate": "Unlocks live savings rate & automatic Forecast compounding",
                "action_label": "Open Cashflow",
                "action_url": "/cashflow",
            }
        )

    baseline_outflow = monthly_outflow if monthly_outflow > 0 else 500_000
    runway_months = float(Decimal(cash_minor) / Decimal(baseline_outflow)) if cash_minor > 0 else 0.0
    if runway_months >= 6.0:
        ef_score = 20
    elif runway_months >= 3.0:
        ef_score = 15
    elif runway_months >= 1.0:
        ef_score = 10
    else:
        ef_score = 5
    ef_metric = f"{runway_months:.1f} mo runway"

    if runway_months < 3.0:
        recs.append(
            {
                "id": "emergency-fund-low-runway",
                "pillar": "cashflow",
                "severity": "high" if runway_months < 1.0 else "medium",
                "title": f"Build Emergency Fund ({runway_months:.1f} Months Runway)",
                "rationale": f"Liquid depository cash ({_fmt_usd(cash_minor)}) covers {runway_months:.1f} months of modeled outflows ({_fmt_usd(baseline_outflow)}/mo).",
                "impact_estimate": "Target 3–6 months of liquid reserves for household resilience",
                "action_label": "Review Accounts",
                "action_url": "/accounts",
            }
        )

    flex = get_flex_budget(db, ctx, scope, month_str)
    if flex["flexible_target_minor"] > 0 and flex["safe_to_spend_minor"] < 0:
        recs.append(
            {
                "id": f"cashflow-flex-over-{month_str}",
                "pillar": "cashflow",
                "severity": "high",
                "title": "Flexible Spending Exceeds Monthly Safe-to-Spend",
                "rationale": f"Flexible spending ({_fmt_usd(flex['flexible_spent_minor'])}) exceeded target ({_fmt_usd(flex['flexible_target_minor'])}) by {_fmt_usd(abs(flex['safe_to_spend_minor']))}.",
                "impact_estimate": "Trim discretionary spend or rebalance Flex targets",
                "action_label": "Adjust Flex Budget",
                "action_url": "/cashflow",
            }
        )

    acc_ids = [a.id for a in accounts]
    if acc_ids:
        uncat_count = (
            db.scalar(
                select(func.count(Transaction.id)).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.category_id.is_(None),
                        Transaction.is_internal_transfer.is_(False),
                        Transaction.status.notin_(("removed", "split_parent")),
                    )
                )
            )
            or 0
        )
        if uncat_count > 0:
            recs.append(
                {
                    "id": "cashflow-uncategorized-txns",
                    "pillar": "cashflow",
                    "severity": "low",
                    "title": f"Categorize {uncat_count} Uncategorized Transactions",
                    "rationale": "Uncategorized transactions reduce Flex Budget and cashflow accuracy.",
                    "impact_estimate": "Create auto-rules for recurring merchants",
                    "action_label": "Review Transactions",
                    "action_url": "/transactions",
                }
            )

    # --- Pillar 4: Forecast, US Benchmark & Milestones ---
    forecast = simulate_forecast(db, ctx, scope)
    m_summary = forecast.get("milestones_summary", [])
    if not m_summary:
        ms_score = 12
        ms_metric = "No milestones yet"
        recs.append(
            {
                "id": "forecast-setup-milestones",
                "pillar": "forecast",
                "severity": "low",
                "title": "Add Life & Retirement Milestones to Your Forecast",
                "rationale": "Adding retirement, 529 college, or home milestones tracks funding readiness over time.",
                "impact_estimate": "Visualize long-term milestone funding gaps early",
                "action_label": "Open Forecast",
                "action_url": "/forecast",
            }
        )
    else:
        funded_cnt = sum(1 for m in m_summary if m["funded"])
        ms_metric = f"{funded_cnt}/{len(m_summary)} funded"
        ms_score = max(6, int((Decimal(funded_cnt) / Decimal(len(m_summary)) * Decimal(20)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
        unfunded = [m for m in m_summary if not m["funded"] and m["gap_minor"] > 0]
        if unfunded:
            m0 = unfunded[0]
            recs.append(
                {
                    "id": f"forecast-milestone-gap-{m0['id']}",
                    "pillar": "forecast",
                    "severity": "high",
                    "title": f"Projected Funding Gap for '{m0['title']}' ({m0['target_year']})",
                    "rationale": f"Projected nominal net worth in {m0['target_year']} trails target ({_fmt_usd(m0['target_amount_minor'])}) by {_fmt_usd(m0['gap_minor'])}.",
                    "impact_estimate": f"Adding ~{_fmt_usd(m0['extra_monthly_needed_minor'])}/mo closes this gap",
                    "action_label": "Open Forecast",
                    "action_url": "/forecast",
                }
            )

    bench = forecast.get("us_benchmark")
    if bench:
        recs.append(
            {
                "id": "forecast-us-scf-benchmark",
                "pillar": "forecast",
                "severity": "low",
                "title": f"US Net Worth Standing: {bench['summary_label']}",
                "rationale": f"Based on Federal Reserve SCF data for ages {bench['age_bracket']} (Median {_fmt_usd(bench['p50_minor'])}, Top 10% {_fmt_usd(bench['p90_minor'])}), you are projected to reach the {bench['projected_percentile']}th percentile.",
                "impact_estimate": "Compare your trajectory in the Forecast tab",
                "action_label": "Open Forecast",
                "action_url": "/forecast",
            }
        )

    # --- Document Directives (v0.14.0, strictly honoring private doc isolation) ---
    if scope == "mine":
        doc_cond = and_(VaultDocument.household_id == ctx.household_id, VaultDocument.owner_user_id == ctx.user_id)
    elif scope == "partner":
        doc_cond = and_(
            VaultDocument.household_id == ctx.household_id,
            VaultDocument.owner_user_id != ctx.user_id,
            VaultDocument.visibility == "household",
        )
    else:
        doc_cond = and_(
            VaultDocument.household_id == ctx.household_id,
            or_(VaultDocument.visibility == "household", VaultDocument.owner_user_id == ctx.user_id),
        )

    directive_rows = list(
        db.execute(
            select(DocumentNote, VaultDocument.title)
            .join(VaultDocument, DocumentNote.document_id == VaultDocument.id)
            .where(and_(doc_cond, DocumentNote.directive_tag != "general"))
            .order_by(DocumentNote.created_at.desc())
        )
    )
    if directive_rows:
        sample_note, sample_title = directive_rows[0]
        pillar_map = {
            "tax_hint": "tax",
            "forecast_hint": "forecast",
            "cashflow_hint": "cashflow",
            "ignore_item": "cashflow",
        }
        recs.append(
            {
                "id": "documents-user-directives",
                "pillar": pillar_map.get(sample_note.directive_tag, "cashflow"),
                "severity": "low",
                "title": f"{len(directive_rows)} Document Directive Note(s) Active",
                "rationale": f"Latest ({sample_note.directive_tag}) on \"{sample_title}\": {sample_note.note_text[:160]}",
                "impact_estimate": "Searchable locally in Ask Your Financial Vault",
                "action_label": "Open Documents",
                "action_url": "/documents",
            }
        )

    # HNW Positioning & Strategy Recommendations + Learning Hub (v2.22.0)
    from app.services.projection_service import compute_us_benchmark

    members = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
    bench = compute_us_benchmark(members, nw_summary["net_worth_minor"], nw_summary["net_worth_minor"])
    hnw_positioning = {
        **bench,
        "current_net_worth_minor": nw_summary["net_worth_minor"],
        "ladder": [
            {"label": "Median (50th)", "percentile": "p50", "threshold_minor": bench["p50_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p50_minor"]},
            {"label": "Top 10%", "percentile": "p90", "threshold_minor": bench["p90_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p90_minor"]},
            {"label": "Top 5%", "percentile": "p95", "threshold_minor": bench["p95_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p95_minor"]},
            {"label": "Top 1%", "percentile": "p99", "threshold_minor": bench["p99_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p99_minor"]},
            {"label": "Top 0.5%", "percentile": "p99.5", "threshold_minor": bench["p99_5_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p99_5_minor"]},
            {"label": "Top 0.1%", "percentile": "p99.9", "threshold_minor": bench["p99_9_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p99_9_minor"]},
            {"label": "Top 0.01%", "percentile": "p99.99", "threshold_minor": bench["p99_99_minor"], "reached": nw_summary["net_worth_minor"] >= bench["p99_99_minor"]},
        ],
    }

    if total_port_minor > 0 and holdings:
        top_h = holdings[0]
        top_bps = (top_h["market_value_minor"] * 10000) // total_port_minor
        if top_bps > 1500:
            pct = top_bps // 100
            recs.append(
                {
                    "id": f"hnw-single-stock-{top_h['symbol'].lower()}",
                    "pillar": "portfolio",
                    "severity": "medium",
                    "title": f"HNW Concentrated Equity Playbook ({top_h['symbol']} at {pct}%)",
                    "rationale": f"{top_h['symbol']} is {pct}% ({_fmt_usd(top_h['market_value_minor'])}) of tracked holdings (>15% threshold). Consider a 10b5-1 selling schedule, Exchange Fund, or Direct Indexing TLH.",
                    "impact_estimate": "Reduces single-issuer tail risk while deferring capital gains",
                    "action_label": "Review Portfolio",
                    "action_url": "/portfolio",
                }
            )

    if nw_summary["net_worth_minor"] >= 100_000_000:
        recs.extend(
            [
                {
                    "id": "hnw-daf-appreciated-stock",
                    "pillar": "tax",
                    "severity": "medium",
                    "title": "Donor-Advised Fund (DAF) Appreciated Stock Gifting",
                    "rationale": f"At {_fmt_usd(nw_summary['net_worth_minor'])} net worth ({bench['top_pct_label']}), donating long-term appreciated shares to a DAF avoids capital gains tax while bunching itemized deductions.",
                    "impact_estimate": "Saves 23.8%–37.1% combined Fed/CA capital gains on gifted lots",
                    "action_label": "Open Tax",
                    "action_url": "/tax",
                },
                {
                    "id": "hnw-umbrella-liability",
                    "pillar": "milestones",
                    "severity": "medium",
                    "title": "Umbrella Liability Coverage Review (>= 1x Net Worth)",
                    "rationale": f"Ensure personal umbrella liability coverage matches at least 1x net worth ({_fmt_usd(nw_summary['net_worth_minor'])}).",
                    "impact_estimate": "Protects liquid & taxable assets against excess liability claims",
                    "action_label": "Open Checklist",
                    "action_url": "/checklist",
                },
                {
                    "id": "hnw-estate-revocable-trust",
                    "pillar": "milestones",
                    "severity": "low",
                    "title": "Estate Tax & Revocable Living Trust Review",
                    "rationale": "Verify revocable trust funding, pour-over wills, and beneficiary designations across all retirement and brokerage accounts.",
                    "impact_estimate": "Avoids probate delays and aligns with estate exemption sunset",
                    "action_label": "Open Forecast",
                    "action_url": "/forecast",
                },
                {
                    "id": "hnw-529-superfunding",
                    "pillar": "tax",
                    "severity": "low",
                    "title": "529 5-Year Gift-Tax Superfunding Evaluation",
                    "rationale": "Evaluate front-loading 5 years of annual gift exclusions into 529 plans for multi-decade tax-free compounding.",
                    "impact_estimate": "Accelerates tax-free education compounding",
                    "action_label": "Open Goals",
                    "action_url": "/forecast",
                },
            ]
        )

    learning_modules = [
        {
            "id": "learn-direct-indexing",
            "title": "Direct Indexing & Systematic Tax-Loss Harvesting",
            "category": "tax",
            "summary": "Harvest individual stock losses in taxable accounts to offset RSU vesting and capital gains.",
            "key_takeaways": [
                "Separate S&P 500 constituents to capture single-stock dispersion losses.",
                "Watch 30-day wash-sale windows across spouse and IRA accounts.",
                "Pair harvested losses with 10b5-1 or RSU diversification sales.",
            ],
        },
        {
            "id": "learn-daf-gifting",
            "title": "Donor-Advised Funds vs. Cash Charitable Giving",
            "category": "tax",
            "summary": "Donate lowest-basis long-term appreciated shares instead of cash to eliminate embedded capital gains.",
            "key_takeaways": [
                "Deduct full fair-market value up to 30% of AGI for appreciated securities.",
                "Bunch 2–3 years of giving into high-income RSU/bonus years to exceed the standard deduction.",
            ],
        },
        {
            "id": "learn-mega-backdoor",
            "title": "Mega Backdoor Roth & Pro-Rata Rule Guardrails",
            "category": "retirement",
            "summary": "Maximize the per-participant IRS 415(c) cap with after-tax 401(k) in-plan Roth conversions.",
            "key_takeaways": [
                "415(c) limit applies per participant—never pool an unused spouse limit.",
                "Convert after-tax contributions promptly to minimize taxable earnings.",
                "Keep Traditional IRA balances at $0 on Dec 31 to avoid Backdoor Roth pro-rata tax.",
            ],
        },
        {
            "id": "learn-umbrella-estate",
            "title": "Umbrella Liability & Revocable Trust Asset Protection",
            "category": "protection",
            "summary": "Scale excess liability coverage and trust titling as household net worth crosses HNW/VHNW tiers.",
            "key_takeaways": [
                "Target umbrella coverage >= 1x exposed net worth.",
                "Verify title on taxable brokerage accounts matches your Revocable Living Trust.",
            ],
        },
        {
            "id": "learn-concentrated-equity",
            "title": "Concentrated Equity Hedging & 10b5-1 Plans",
            "category": "portfolio",
            "summary": "Systematically de-risk single-stock concentration above 15% of investable assets.",
            "key_takeaways": [
                "Automate sell-at-vest for new RSUs to prevent tax + concentration drift.",
                "Evaluate Exchange Funds for low-basis legacy shares held >1 year.",
            ],
        },
    ]

    health_pillars = [
        {"key": "savings_rate", "label": "Savings Rate", "score": savings_score, "max_score": 20, "metric": savings_metric, "status": _pillar_status(savings_score)},
        {"key": "emergency_fund", "label": "Emergency Fund", "score": ef_score, "max_score": 20, "metric": ef_metric, "status": _pillar_status(ef_score)},
        {"key": "portfolio", "label": "Portfolio", "score": port_score, "max_score": 20, "metric": port_metric, "status": _pillar_status(port_score)},
        {"key": "tax_efficiency", "label": "Tax Efficiency", "score": tax_score, "max_score": 20, "metric": tax_metric, "status": _pillar_status(tax_score)},
        {"key": "milestones", "label": "Milestones", "score": ms_score, "max_score": 20, "metric": ms_metric, "status": _pillar_status(ms_score)},
    ]
    health_score = sum(p["score"] for p in health_pillars)
    if health_score >= 85:
        health_grade = "Excellent"
    elif health_score >= 70:
        health_grade = "Strong"
    elif health_score >= 50:
        health_grade = "Building"
    else:
        health_grade = "Needs Attention"

    filtered = []
    counts = {"high": 0, "medium": 0, "low": 0}
    for r in recs:
        is_dis = r["id"] in dismissed_ids
        r["dismissed"] = is_dis
        if is_dis and not include_dismissed:
            continue
        counts[r["severity"]] += 1
        filtered.append(r)

    return {
        "scope": scope,
        "generated_at": datetime.now(UTC).isoformat(),
        "disclaimer": ADVISOR_DISCLAIMER,
        "health_score": health_score,
        "health_grade": health_grade,
        "health_pillars": health_pillars,
        "summary_counts": counts,
        "recommendations": filtered,
        "hnw_positioning": hnw_positioning,
        "learning_modules": learning_modules,
    }
