"""Exact Decimal Loan & Mortgage Amortization Engine (v3.2.0)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any


def _add_months(dt: date, months: int) -> date:
    y = dt.year + (dt.month - 1 + months) // 12
    m = (dt.month - 1 + months) % 12 + 1
    day = min(dt.day, 28)
    return date(y, m, day)


def _compute_standard_payment(principal_minor: int, apr_bps: int, term_months: int) -> int:
    if principal_minor <= 0 or term_months <= 0:
        return 0
    if apr_bps == 0:
        return int((Decimal(principal_minor) / Decimal(term_months)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    r = Decimal(apr_bps) / Decimal("10000") / Decimal("12")
    one_plus_r_n = (Decimal("1") + r) ** term_months
    pmt = (Decimal(principal_minor) * r * one_plus_r_n) / (one_plus_r_n - Decimal("1"))
    return max(1, int(pmt.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))


def _run_schedule(
    principal_minor: int,
    apr_bps: int,
    base_payment_minor: int,
    extra_monthly_minor: int,
    start_dt: date,
    max_months: int = 1200,
) -> tuple[list[dict[str, Any]], int]:
    r = Decimal(apr_bps) / Decimal("10000") / Decimal("12")
    bal = principal_minor
    total_interest = 0
    schedule: list[dict[str, Any]] = []
    month_idx = 0

    while bal > 0 and month_idx < max_months:
        month_idx += 1
        interest = (
            int((Decimal(bal) * r).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if apr_bps > 0
            else 0
        )
        planned = base_payment_minor + max(0, extra_monthly_minor)
        if planned <= interest and apr_bps > 0:
            raise ValueError("Monthly payment must exceed monthly interest to avoid negative amortization.")
        if bal + interest <= planned:
            principal_paid = bal
            payment = principal_paid + interest
            bal = 0
        else:
            payment = planned
            principal_paid = payment - interest
            bal = bal - principal_paid
        total_interest += interest
        schedule.append(
            {
                "month": month_idx,
                "date": _add_months(start_dt, month_idx).isoformat(),
                "payment_minor": payment,
                "principal_minor": principal_paid,
                "interest_minor": interest,
                "remaining_balance_minor": bal,
            }
        )
    return schedule, total_interest


def compute_loan_amortization(
    principal_minor: int,
    apr_bps: int,
    term_months: int,
    *,
    extra_monthly_minor: int = 0,
    monthly_payment_minor: int | None = None,
    start_date: date | None = None,
) -> dict[str, Any]:
    """Compute exact Decimal loan/mortgage amortization schedule and extra-payment savings."""
    start_dt = start_date or date.today()
    principal = max(0, int(principal_minor))
    apr = max(0, int(apr_bps))
    term = max(1, int(term_months))
    extra = max(0, int(extra_monthly_minor))

    if principal == 0:
        return {
            "principal_minor": 0,
            "apr_bps": apr,
            "term_months": term,
            "extra_monthly_minor": extra,
            "monthly_payment_minor": 0,
            "remaining_months": 0,
            "payoff_date": start_dt.isoformat(),
            "total_interest_minor": 0,
            "months_saved": 0,
            "interest_saved_minor": 0,
            "accelerated_payoff_date": start_dt.isoformat(),
            "schedule": [],
        }

    base_pmt = (
        int(monthly_payment_minor)
        if monthly_payment_minor is not None and monthly_payment_minor > 0
        else _compute_standard_payment(principal, apr, term)
    )

    base_sched, base_interest = _run_schedule(principal, apr, base_pmt, 0, start_dt)
    base_months = len(base_sched)
    base_payoff = base_sched[-1]["date"] if base_sched else start_dt.isoformat()

    if extra > 0:
        acc_sched, acc_interest = _run_schedule(principal, apr, base_pmt, extra, start_dt)
        acc_months = len(acc_sched)
        acc_payoff = acc_sched[-1]["date"] if acc_sched else start_dt.isoformat()
        months_saved = max(0, base_months - acc_months)
        interest_saved = max(0, base_interest - acc_interest)
        out_sched = acc_sched
        out_interest = acc_interest
        out_months = acc_months
    else:
        months_saved = 0
        interest_saved = 0
        acc_payoff = base_payoff
        out_sched = base_sched
        out_interest = base_interest
        out_months = base_months

    return {
        "principal_minor": principal,
        "apr_bps": apr,
        "term_months": term,
        "extra_monthly_minor": extra,
        "monthly_payment_minor": base_pmt,
        "remaining_months": out_months,
        "payoff_date": base_payoff,
        "total_interest_minor": out_interest,
        "months_saved": months_saved,
        "interest_saved_minor": interest_saved,
        "accelerated_payoff_date": acc_payoff,
        "schedule": out_sched,
    }
