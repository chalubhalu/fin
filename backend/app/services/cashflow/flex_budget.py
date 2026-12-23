"""Flex Budget & Structured Cashflow Modeler (V36-BE-03, split from cashflow_service.py)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import (
    AuditLog,
    CashflowModelRecord,
    PaystubSnapshot,
    User,
    new_uuid,
)
from app.db.repository import ViewerContext



def _monthly_equivalent(amount_minor: int, cadence: str) -> int:
    amt = Decimal(amount_minor)
    if cadence == "semi_monthly":
        return int((amt * Decimal(2)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    if cadence == "biweekly":
        return int((amt * Decimal(26) / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    if cadence == "annual":
        return int((amt / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    return int(amt)


def _monthly_reserve(annual_amount_minor: int) -> int:
    return int((Decimal(annual_amount_minor) / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _seed_default_model(db: Session, household_id: str) -> CashflowModelRecord:
    users = list(db.scalars(select(User).where(User.household_id == household_id)))
    paystubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(PaystubSnapshot.household_id == household_id)
            .order_by(PaystubSnapshot.pay_date.desc())
        )
    )
    latest_stub_by_user: dict[str, PaystubSnapshot] = {}
    for s in paystubs:
        if s.partner_user_id not in latest_stub_by_user:
            latest_stub_by_user[s.partner_user_id] = s

    income_streams: list[dict[str, Any]] = []
    for u in users:
        stub = latest_stub_by_user.get(u.id)
        if stub and stub.ytd_gross_minor > 0 and stub.periods_elapsed > 0:
            annualized = int(
                (Decimal(stub.ytd_gross_minor) / Decimal(stub.periods_elapsed) * Decimal(stub.pay_periods_per_year))
                .quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
            income_streams.append(
                {
                    "id": str(uuid.uuid4()),
                    "name": f"{u.display_name} W-2",
                    "owner_user_id": u.id,
                    "cadence": "annual",
                    "amount_minor": annualized,
                    "is_pretax": False,
                }
            )
        elif u.annual_compensation_minor and u.annual_compensation_minor > 0:
            income_streams.append(
                {
                    "id": str(uuid.uuid4()),
                    "name": f"{u.display_name} Compensation",
                    "owner_user_id": u.id,
                    "cadence": "annual",
                    "amount_minor": int(u.annual_compensation_minor),
                    "is_pretax": False,
                }
            )

    stmt = (
        sqlite_insert(CashflowModelRecord)
        .values(
            id=new_uuid(),
            household_id=household_id,
            income_streams_json=json.dumps(income_streams),
            fixed_expenses_json=json.dumps([]),
            everyday_expenses_json=json.dumps({"low_minor": 0, "typical_minor": 0, "high_minor": 0, "categories": []}),
            sporadic_buckets_json=json.dumps([]),
        )
        .on_conflict_do_nothing(index_elements=["household_id"])
    )
    db.execute(stmt)
    db.commit()
    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == household_id))
    assert record is not None
    return record


def _default_effective_tax_bps(db: Session, ctx: ViewerContext, scope: str) -> int:
    try:
        from app.services.tax_service import compute_tax_estimate

        est = compute_tax_estimate(db, ctx, datetime.now(UTC).year, scope=scope, _include_reconciliation=False)  # type: ignore[arg-type]
        gross = int(est.get("annualized_gross_minor", 0))
        if gross > 0:
            total_tax = int(est.get("total_liability_minor", 0)) + int(est.get("fica_total_liability_minor", 0))
            bps = int((Decimal(total_tax) * Decimal("10000") / Decimal(gross)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            return max(0, min(6500, bps))
    except Exception:
        pass
    return 3500


def _deduplicate_income_streams(raw_streams: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate income streams by normalized (owner_user_id, name) preferring authoritative / taxed entries."""
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    order: list[tuple[str, str]] = []
    for inc in raw_streams:
        if not isinstance(inc, dict):
            continue
        owner_k = str(inc.get("owner_user_id") or "").strip().lower()
        name_k = " ".join(str(inc.get("name") or "income").strip().lower().split())
        key = (owner_k, name_k)
        if key not in by_key:
            by_key[key] = dict(inc)
            order.append(key)
            continue
        prev = by_key[key]
        prev_score = (
            1 if prev.get("source_document_id") else 0,
            1 if int(prev.get("effective_tax_bps") or 0) > 0 else 0,
            1 if prev.get("auto_fed") else 0,
            int(prev.get("effective_tax_bps") or 0),
        )
        cur_score = (
            1 if inc.get("source_document_id") else 0,
            1 if int(inc.get("effective_tax_bps") or 0) > 0 else 0,
            1 if inc.get("auto_fed") else 0,
            int(inc.get("effective_tax_bps") or 0),
        )
        winner = dict(inc) if cur_score > prev_score else dict(prev)
        loser = prev if cur_score > prev_score else inc
        if winner.get("effective_tax_bps") is None and loser.get("effective_tax_bps") is not None:
            winner["effective_tax_bps"] = loser["effective_tax_bps"]
        if not winner.get("pretax_deductions_monthly_minor") and loser.get("pretax_deductions_monthly_minor"):
            winner["pretax_deductions_monthly_minor"] = loser["pretax_deductions_monthly_minor"]
        if not winner.get("source_document_id") and loser.get("source_document_id"):
            winner["source_document_id"] = loser["source_document_id"]
            winner["source_document_title"] = loser["source_document_title"]
        by_key[key] = winner
    return [by_key[k] for k in order]


def _compute_response(
    record: CashflowModelRecord,
    ctx: ViewerContext,
    scope: str,
    default_tax_bps: int = 0,
) -> dict[str, Any]:
    raw_incomes: list[dict[str, Any]] = _deduplicate_income_streams(json.loads(record.income_streams_json or "[]"))
    raw_fixed: list[dict[str, Any]] = json.loads(record.fixed_expenses_json or "[]")
    raw_everyday: dict[str, Any] = json.loads(record.everyday_expenses_json or "{}")
    raw_sporadic: list[dict[str, Any]] = json.loads(record.sporadic_buckets_json or "[]")
    raw_allocs: list[dict[str, Any]] = json.loads(getattr(record, "investment_allocations_json", "[]") or "[]")

    income_streams: list[dict[str, Any]] = []
    for inc in raw_incomes:
        owner_id = inc.get("owner_user_id")
        if scope == "mine" and owner_id not in (ctx.user_id, None):
            continue
        if scope == "partner" and (owner_id is None or owner_id == ctx.user_id):
            continue
        cadence = str(inc.get("cadence") or "monthly")
        amt = int(inc.get("amount_minor", 0))
        monthly_eq = _monthly_equivalent(amt, cadence)
        gross_m = int(inc["gross_monthly_minor"]) if inc.get("gross_monthly_minor") is not None else monthly_eq
        pretax_m = int(inc.get("pretax_deductions_monthly_minor") or 0)
        is_gross_w2 = bool(
            inc.get("gross_monthly_minor") is not None
            or inc.get("is_pretax") is True
            or inc.get("auto_fed") is True
        )
        if inc.get("effective_tax_bps") is not None:
            eff_bps = int(inc["effective_tax_bps"])
        else:
            eff_bps = default_tax_bps if is_gross_w2 else 0
        taxable_m = max(0, gross_m - pretax_m)
        tax_m = int((Decimal(taxable_m) * Decimal(eff_bps) / Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        net_m = max(0, taxable_m - tax_m)
        income_streams.append(
            {
                "id": inc.get("id") or str(uuid.uuid4()),
                "name": str(inc.get("name") or "Income"),
                "owner_user_id": owner_id,
                "cadence": cadence,
                "amount_minor": amt,
                "monthly_equivalent_minor": monthly_eq,
                "is_pretax": bool(inc.get("is_pretax", False)),
                "gross_monthly_minor": gross_m,
                "effective_tax_bps": eff_bps,
                "pretax_deductions_monthly_minor": pretax_m,
                "tax_monthly_minor": tax_m,
                "net_monthly_minor": net_m,
                "source_document_id": inc.get("source_document_id"),
                "source_document_title": inc.get("source_document_title"),
                "is_overridden": bool(inc.get("is_overridden", False)),
            }
        )

    fixed_expenses = [
        {
            "id": fx.get("id") or str(uuid.uuid4()),
            "name": str(fx.get("name") or "Fixed Expense"),
            "category": str(fx.get("category") or "Other"),
            "monthly_amount_minor": int(fx.get("monthly_amount_minor", 0)),
        }
        for fx in raw_fixed
    ]

    categories = [
        {
            "name": str(c.get("name") or "Everyday"),
            "low_minor": int(c.get("low_minor", 0)),
            "typical_minor": int(c.get("typical_minor", 0)),
            "high_minor": int(c.get("high_minor", 0)),
        }
        for c in raw_everyday.get("categories", [])
    ]
    ev_low = int(raw_everyday.get("low_minor", 0))
    ev_typical = int(raw_everyday.get("typical_minor", 0))
    ev_high = int(raw_everyday.get("high_minor", 0))
    if categories and ev_low == 0 and ev_typical == 0 and ev_high == 0:
        ev_low = sum(c["low_minor"] for c in categories)
        ev_typical = sum(c["typical_minor"] for c in categories)
        ev_high = sum(c["high_minor"] for c in categories)

    sporadic_buckets = [
        {
            "id": sp.get("id") or str(uuid.uuid4()),
            "name": str(sp.get("name") or "Sporadic Bucket"),
            "annual_amount_minor": int(sp.get("annual_amount_minor", 0)),
            "monthly_reserve_minor": _monthly_reserve(int(sp.get("annual_amount_minor", 0))),
        }
        for sp in raw_sporadic
    ]

    investment_allocations = [
        {
            "id": al.get("id") or str(uuid.uuid4()),
            "label": str(al.get("label") or "Investment Allocation"),
            "target_account_id": al.get("target_account_id"),
            "account_name": al.get("account_name"),
            "monthly_amount_minor": int(al.get("monthly_amount_minor", 0)),
            "source": str(al.get("source") or "post_tax_surplus"),
            "source_document_id": al.get("source_document_id"),
            "source_document_title": al.get("source_document_title"),
            "is_overridden": bool(al.get("is_overridden", False)),
        }
        for al in raw_allocs
    ]

    monthly_gross = sum(i["gross_monthly_minor"] for i in income_streams)
    monthly_tax = sum(i["tax_monthly_minor"] for i in income_streams)
    monthly_net = sum(i["net_monthly_minor"] for i in income_streams)
    monthly_income = monthly_net
    monthly_fixed = sum(f["monthly_amount_minor"] for f in fixed_expenses)
    monthly_sporadic = sum(s["monthly_reserve_minor"] for s in sporadic_buckets)
    monthly_alloc_inv = sum(a["monthly_amount_minor"] for a in investment_allocations)
    total_pretax_ded = sum(i["pretax_deductions_monthly_minor"] for i in income_streams)
    payroll_pretax_alloc = sum(a["monthly_amount_minor"] for a in investment_allocations if a["source"] == "payroll_pretax")
    unsubtracted_pretax_alloc = max(0, payroll_pretax_alloc - total_pretax_ded)
    non_pretax_employee_alloc = sum(
        a["monthly_amount_minor"]
        for a in investment_allocations
        if a["source"] not in ("employer_match", "payroll_pretax")
    )
    surplus_funded_alloc = non_pretax_employee_alloc + unsubtracted_pretax_alloc

    savings_low = monthly_income - monthly_fixed - ev_high - monthly_sporadic
    savings_typical = monthly_income - monthly_fixed - ev_typical - monthly_sporadic
    savings_high = monthly_income - monthly_fixed - ev_low - monthly_sporadic
    monthly_unallocated = savings_typical - surplus_funded_alloc

    if monthly_income > 0:
        savings_rate_bps = int(
            (Decimal(savings_typical) / Decimal(monthly_income) * Decimal(10000)).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )
    else:
        savings_rate_bps = 0

    return {
        "scope": scope,
        "income_streams": income_streams,
        "fixed_expenses": fixed_expenses,
        "everyday_expenses": {
            "low_minor": ev_low,
            "typical_minor": ev_typical,
            "high_minor": ev_high,
            "categories": categories,
        },
        "sporadic_buckets": sporadic_buckets,
        "investment_allocations": investment_allocations,
        "summary": {
            "monthly_gross_income_minor": monthly_gross,
            "monthly_tax_minor": monthly_tax,
            "monthly_net_income_minor": monthly_net,
            "monthly_income_minor": monthly_income,
            "monthly_fixed_minor": monthly_fixed,
            "monthly_everyday_low_minor": ev_low,
            "monthly_everyday_typical_minor": ev_typical,
            "monthly_everyday_high_minor": ev_high,
            "monthly_sporadic_minor": monthly_sporadic,
            "monthly_allocated_investments_minor": monthly_alloc_inv,
            "monthly_unallocated_cash_minor": monthly_unallocated,
            "projected_monthly_savings_low_minor": savings_low,
            "projected_monthly_savings_typical_minor": savings_typical,
            "projected_monthly_savings_high_minor": savings_high,
            "savings_rate_typical_bps": savings_rate_bps,
        },
    }


def get_cashflow_model(
    db: Session,
    ctx: ViewerContext,
    scope: str = "household",
    *,
    _include_reconciliation: bool = True,
) -> dict[str, Any]:
    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == ctx.household_id))
    if record is None:
        record = _seed_default_model(db, ctx.household_id)
    resp = _compute_response(record, ctx, scope, default_tax_bps=_default_effective_tax_bps(db, ctx, scope))
    if _include_reconciliation:
        try:
            from app.services.income_reconciliation import reconcile_income_sources

            resp["income_reconciliation"] = reconcile_income_sources(
                db,
                ctx,
                scope=scope,  # type: ignore[arg-type]
                cashflow_model=resp,
            )
        except Exception:
            pass
    return resp


def update_cashflow_model(
    db: Session,
    ctx: ViewerContext,
    payload: dict[str, Any],
    scope: str = "household",
) -> dict[str, Any]:
    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == ctx.household_id))
    if record is None:
        record = _seed_default_model(db, ctx.household_id)

    record.income_streams_json = json.dumps(_deduplicate_income_streams(payload.get("income_streams", [])))
    record.fixed_expenses_json = json.dumps(payload.get("fixed_expenses", []))
    record.everyday_expenses_json = json.dumps(payload.get("everyday_expenses", {}))
    record.sporadic_buckets_json = json.dumps(payload.get("sporadic_buckets", []))
    if "investment_allocations" in payload:
        record.investment_allocations_json = json.dumps(payload.get("investment_allocations", []))
    record.updated_at = datetime.now(UTC).isoformat()

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="cashflow.model_update",
            target_type="cashflow_model",
            target_id=record.id,
            metadata_json=json.dumps({"scope": scope}),
        )
    )
    db.commit()
    db.refresh(record)
    return _compute_response(record, ctx, scope, default_tax_bps=_default_effective_tax_bps(db, ctx, scope))


