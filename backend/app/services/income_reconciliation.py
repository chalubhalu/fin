"""Structural Cashflow <-> Tax Income Reconciliation Service (v3.12.0)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PaystubSnapshot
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
    rsu_thresh = max(500_000, int(0.1 * max(cf_annual_gross, 1)))
    drift_thresh = max(500_000, int(0.1 * max(cf_annual_gross, tx_gross, 1)))

    if cf_stream_count > tx_count and tx_count >= 0 and gap_minor > 500_000:
        status = "missing_tax_w2"
        summary = (
            f"Cashflow models {cf_stream_count} income stream{'s' if cf_stream_count != 1 else ''} "
            f"({_fmt_usd(cf_annual_gross)}/yr) but Taxes only has {tx_count} paystub/W-2 "
            f"({_fmt_usd(tx_gross)}/yr) — difference: {_fmt_usd(gap_minor)}/yr."
        )
        action_label = "Upload Missing Paystub / W-2"
        action_route = "/documents"
    elif tx_count > cf_stream_count and gap_minor < -500_000:
        status = "missing_cashflow_stream"
        summary = (
            f"Taxes has {tx_count} income source{'s' if tx_count != 1 else ''} "
            f"({_fmt_usd(tx_gross)}/yr) but Cashflow only models {cf_stream_count} stream{'s' if cf_stream_count != 1 else ''} "
            f"({_fmt_usd(cf_annual_gross)}/yr) — difference: {_fmt_usd(abs_gap)}/yr."
        )
        action_label = "Update Cashflow Model"
        action_route = "/cashflow"
    elif has_rsu_stream and abs_gap > rsu_thresh:
        status = "rsu_gap"
        summary = (
            f"Cashflow ({_fmt_usd(cf_annual_gross)}/yr, incl. RSU/equity) differs from Taxes "
            f"({_fmt_usd(tx_gross)}/yr) by {_fmt_usd(abs_gap)}/yr."
        )
        action_label = "Review Paystubs & RSU Vesting"
        action_route = "/documents" if gap_minor > 0 else "/cashflow"
    elif abs_gap > drift_thresh:
        status = "amount_drift"
        summary = (
            f"Cashflow annualized gross ({_fmt_usd(cf_annual_gross)}/yr) differs from Tax estimate "
            f"({_fmt_usd(tx_gross)}/yr) by {_fmt_usd(abs_gap)}/yr."
        )
        action_label = "Review Tax Docs" if gap_minor > 0 else "Update Cashflow Model"
        action_route = "/documents" if gap_minor > 0 else "/cashflow"
    else:
        status = "reconciled"
        summary = (
            f"Cashflow ({_fmt_usd(cf_annual_gross)}/yr) and Taxes ({_fmt_usd(tx_gross)}/yr) are aligned."
        )
        action_label = None
        action_route = None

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
