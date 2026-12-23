"""Structural Cashflow <-> Tax Income Reconciliation Service (v3.12.0)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import PaystubSnapshot, User
from app.db.repository import ScopeType, ViewerContext

_RSU_TOKENS = ("rsu", "gsu", "equity", "stock", "vest", "espp")


def _fmt_usd(minor: int) -> str:
    dollars = int(round(int(minor) / 100))
    return f"-${abs(dollars):,}" if dollars < 0 else f"${dollars:,}"


def reconcile_income_sources(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    tax_year: int | None = None,
    *,
    cashflow_model: dict[str, Any] | None = None,
    tax_annual_gross_minor: int | None = None,
    tax_source_count: int | None = None,
    tax_data_source: str | None = None,
) -> dict[str, Any]:
    """Compare Cashflow Model annualized gross income against Tax Engine paystub/W-2/return sources."""
    eff_year = int(tax_year or date.today().year)

    if cashflow_model is None:
        from app.services.cashflow.flex_budget import get_cashflow_model

        cashflow_model = get_cashflow_model(db, ctx, scope=scope, _include_reconciliation=False)

    raw_streams = cashflow_model.get("income_streams") or []
    active_streams = [
        s for s in raw_streams if int(s.get("monthly_amount_minor") or s.get("amount_minor") or 0) > 0
    ]
    cf_stream_count = len(active_streams)
    cf_summary = cashflow_model.get("summary") or {}
    cf_annual_gross = int(cf_summary.get("monthly_gross_income_minor") or 0) * 12
    has_rsu_stream = any(
        any(tok in f"{s.get('name', '')} {s.get('type', '')} {s.get('stream_type', '')}".lower() for tok in _RSU_TOKENS)
        for s in active_streams
    )

    if tax_annual_gross_minor is None or tax_source_count is None:
        from app.services.tax_service import compute_tax_estimate

        tx = compute_tax_estimate(db, ctx, tax_year=eff_year, scope=scope, _include_reconciliation=False)
        tax_annual_gross_minor = int(tx.get("annualized_gross_minor") or 0)
        tax_data_source = str(tx.get("data_source") or "estimate")
        if tax_source_count is None:
            # Count distinct partners with paystubs for eff_year (or 1 if filed return present without paystubs)
            stubs = list(
                db.scalars(
                    select(PaystubSnapshot).where(
                        PaystubSnapshot.household_id == ctx.household_id,
                        PaystubSnapshot.tax_year == eff_year,
                    )
                )
            )
            if scope == "mine":
                stubs = [p for p in stubs if p.partner_user_id == ctx.user_id]
            elif scope == "partner":
                stubs = [p for p in stubs if p.partner_user_id != ctx.user_id]
            distinct_partners = {p.partner_user_id for p in stubs}
            if distinct_partners:
                tax_source_count = len(distinct_partners)
            elif tx.get("filed_return") or tax_annual_gross_minor > 0:
                tax_source_count = 1
            else:
                tax_source_count = 0

    tx_gross = int(tax_annual_gross_minor or 0)
    tx_count = int(tax_source_count or 0)
    tx_src = str(tax_data_source or "estimate")
    gap_minor = cf_annual_gross - tx_gross

    if tx_src == "filed_return" or eff_year < date.today().year:
        return {
            "status": "filed_return",
            "tax_year": eff_year,
            "cashflow_stream_count": cf_stream_count,
            "cashflow_annual_gross_minor": cf_annual_gross,
            "tax_source_count": tx_count,
            "tax_annual_gross_minor": tx_gross,
            "tax_data_source": tx_src,
            "gap_minor": 0,
            "has_rsu_stream": has_rsu_stream,
            "summary": f"Derived from filed {eff_year} tax return actuals.",
            "action_label": None,
            "action_route": None,
        }

    if cf_annual_gross <= 0 and tx_gross <= 0:
        return {
            "status": "no_data",
            "tax_year": eff_year,
            "cashflow_stream_count": cf_stream_count,
            "cashflow_annual_gross_minor": cf_annual_gross,
            "tax_source_count": tx_count,
            "tax_annual_gross_minor": tx_gross,
            "tax_data_source": tx_src,
            "gap_minor": 0,
            "has_rsu_stream": has_rsu_stream,
            "summary": "Add income streams in Cashflow or upload a paystub/W-2 to reconcile annual income.",
            "action_label": "Upload Paystub or W-2",
            "action_route": "/documents",
        }

    abs_gap = abs(gap_minor)
    if scope == "household":
        expected_partner_count = max(
            1,
            int(
                db.scalar(
                    select(func.count()).select_from(User).where(User.household_id == ctx.household_id)
                )
                or 1
            ),
        )
    else:
        expected_partner_count = 1

    reconciled_pct = 0.30 if has_rsu_stream else 0.25
    reconciled_thresh = max(500_000, int(reconciled_pct * max(cf_annual_gross, tx_gross, 1)))

    if tx_count < expected_partner_count and cf_annual_gross > 0:
        status = "missing_tax_w2"
        summary = (
            f"Taxes has YTD paystubs for {tx_count} of {expected_partner_count} "
            f"household partner{'s' if expected_partner_count != 1 else ''} "
            f"({_fmt_usd(tx_gross)}/yr) vs Cashflow {_fmt_usd(cf_annual_gross)}/yr — "
            f"difference: {_fmt_usd(abs_gap)}/yr."
        )
        action_label = "Upload Missing Paystub / W-2"
        action_route = "/documents"
    elif tx_count > 0 and cf_stream_count == 0 and gap_minor < -500_000:
        status = "missing_cashflow_stream"
        summary = (
            f"Taxes has {tx_count} income source{'s' if tx_count != 1 else ''} "
            f"({_fmt_usd(tx_gross)}/yr) but Cashflow models 0 streams "
            f"— difference: {_fmt_usd(abs_gap)}/yr."
        )
        action_label = "Update Cashflow Model"
        action_route = "/cashflow"
    elif abs_gap <= reconciled_thresh:
        status = "reconciled"
        summary = (
            f"Cashflow ({_fmt_usd(cf_annual_gross)}/yr) and Taxes ({_fmt_usd(tx_gross)}/yr) are aligned."
        )
        action_label = None
        action_route = None
    else:
        status = "rsu_gap" if has_rsu_stream else "amount_drift"
        summary = (
            f"Cashflow projects {_fmt_usd(cf_annual_gross)}/yr vs {_fmt_usd(tx_gross)}/yr "
            f"annualized from YTD paystubs — difference {_fmt_usd(abs_gap)}/yr (often RSU/bonus timing)."
        )
        action_label = "Review Cashflow Model"
        action_route = "/cashflow"

    return {
        "status": status,
        "tax_year": eff_year,
        "cashflow_stream_count": cf_stream_count,
        "cashflow_annual_gross_minor": cf_annual_gross,
        "tax_source_count": tx_count,
        "tax_annual_gross_minor": tx_gross,
        "tax_data_source": tx_src,
        "gap_minor": gap_minor,
        "has_rsu_stream": has_rsu_stream,
        "summary": summary,
        "action_label": action_label,
        "action_route": action_route,
    }
