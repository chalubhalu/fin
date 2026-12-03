"""Quantified Annual Goals service (v3.7.0, split from planning_service.py)."""
from __future__ import annotations

from datetime import date, datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AnnualGoalRecord,
    HouseholdDependent,
    PaystubSnapshot,
    User,
)
from app.db.repository import ScopeType, ViewerContext
from app.errors import ApiError

from app.services.planning.calendar import _scope_cond

def _irs_401k_limits_for_age(age: int) -> tuple[int, int, int]:
    """Return 2026 IRS (402g_limit_minor, 415c_limit_minor, ira_limit_minor) for a participant's age."""
    if age < 50:
        return (2_450_000, 7_200_000, 700_000)
    if 60 <= age <= 63:
        return (3_575_000, 8_325_000, 800_000)
    return (3_250_000, 8_000_000, 800_000)


def _goal_dto(
    *,
    gid: str,
    key: str,
    title: str,
    category: str,
    target_minor: int,
    contributed_minor: int,
    is_auto_fed: bool,
    is_custom: bool,
    months_left: int,
    member_breakdown: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    remaining = max(0, target_minor - contributed_minor)
    progress_bps = (
        min(10000, int((Decimal(contributed_minor) * Decimal("10000") / Decimal(target_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)))
        if target_minor > 0
        else 0
    )
    pace = remaining // max(1, months_left)
    dto: dict[str, Any] = {
        "id": gid,
        "key": key,
        "title": title,
        "category": category,
        "target_minor": target_minor,
        "contributed_minor": contributed_minor,
        "remaining_minor": remaining,
        "progress_bps": progress_bps,
        "monthly_pace_needed_minor": pace,
        "is_auto_fed": is_auto_fed,
        "is_custom": is_custom,
    }
    if member_breakdown is not None:
        dto["member_breakdown"] = member_breakdown
    return dto


def get_annual_goals(db: Session, ctx: ViewerContext, year: int, scope: ScopeType = "household") -> dict[str, Any]:
    today = date.today()
    months_left = max(1, 13 - today.month) if year == today.year else 12

    users = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
    if scope == "mine":
        scoped_users = [u for u in users if u.id == ctx.user_id]
    elif scope == "partner":
        scoped_users = [u for u in users if u.id != ctx.user_id]
    else:
        scoped_users = users
    scoped_user_ids = {u.id for u in scoped_users}

    stubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == year))
            .order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())
        )
    )
    latest_by_partner: dict[str, PaystubSnapshot] = {}
    for s in stubs:
        if s.partner_user_id in scoped_user_ids and s.partner_user_id not in latest_by_partner:
            latest_by_partner[s.partner_user_id] = s

    total_401k = sum(s.ytd_pretax_401k_minor for s in latest_by_partner.values())
    total_aftertax_401k = sum(s.ytd_aftertax_401k_minor for s in latest_by_partner.values())
    total_hsa = sum(s.ytd_pretax_hsa_minor + s.ytd_hsa_er_seed_minor for s in latest_by_partner.values())
    total_529 = sum(s.ytd_529_minor for s in latest_by_partner.values())

    # Augment total_529 with actual YTD 529 account funding transactions + bank-to-529 transfers + statement fallback
    from app.db.models import PortfolioStatement, Transaction
    from app.db.repository import scoped_accounts_stmt
    from app.services.cashflow_service import match_investment_account_from_tx
    from app.services.portfolio_math import _classify_portfolio_account_type, attribute_minor

    scoped_accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    accs_529 = [
        a
        for a in scoped_accs
        if _classify_portfolio_account_type(a) == "education"
        or "529" in f"{a.account_subtype or ''} {a.name or ''} {a.institution_id or ''}".lower()
    ]
    if accs_529:
        acc_529_ids = {a.id for a in accs_529}
        dep_accs = [a for a in scoped_accs if a.id not in acc_529_ids and not a.is_liability]
        yr_start, yr_end = date(year, 1, 1), date(year, 12, 31)
        all_yr_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_([a.id for a in scoped_accs]),
                        Transaction.posted_date >= yr_start,
                        Transaction.posted_date <= yr_end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
        pos_529_keys: list[tuple[str, int, date]] = []
        tx_529_sum = 0
        for tx in all_yr_txs:
            if tx.account_id in acc_529_ids and tx.amount_minor > 0:
                desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''}".lower()
                if any(k in desc_low for k in ("dividend", "interest", "reinvest", "sell ")):
                    continue
                acc_obj = next(a for a in accs_529 if a.id == tx.account_id)
                split_bps = 10000 if scope == "household" else (5000 if acc_obj.visibility == "household" else 10000)
                amt = attribute_minor(tx.amount_minor, split_bps)
                if amt > 0:
                    tx_529_sum += amt
                    pos_529_keys.append((tx.account_id, amt, tx.posted_date))

        for tx in all_yr_txs:
            if tx.account_id not in acc_529_ids and tx.amount_minor < 0:
                matched = match_investment_account_from_tx(tx, accs_529, dep_accs)
                if matched is not None and matched.id in acc_529_ids:
                    amt = abs(tx.amount_minor)
                    dup_idx = next(
                        (
                            i
                            for i, (aid, k_amt, k_dt) in enumerate(pos_529_keys)
                            if aid == matched.id and k_amt == amt and abs((k_dt - tx.posted_date).days) <= 10
                        ),
                        None,
                    )
                    if dup_idx is not None:
                        pos_529_keys.pop(dup_idx)
                        continue
                    tx_529_sum += amt

        if tx_529_sum > 0:
            total_529 += tx_529_sum
        elif total_529 == 0:
            stmt_529_sum = sum(
                st.net_contributions_minor
                for st in db.scalars(
                    select(PortfolioStatement).where(
                        and_(
                            PortfolioStatement.account_id.in_(list(acc_529_ids)),
                            PortfolioStatement.period_start >= yr_start,
                            PortfolioStatement.period_end <= yr_end,
                            PortfolioStatement.net_contributions_minor > 0,
                        )
                    )
                )
            )
            total_529 += stmt_529_sum

    # Age-aware per-participant IRS limits (never pool an empty spouse's $72k 415(c) into Mega Backdoor)
    target_401k = 0
    target_mega = 0
    target_ira = 0
    breakdown_401k: list[dict[str, Any]] = []
    breakdown_mega: list[dict[str, Any]] = []
    breakdown_ira: list[dict[str, Any]] = []

    for u in scoped_users:
        age = (year - u.birth_year) if u.birth_year else 35
        lim_402g, lim_415c, lim_ira = _irs_401k_limits_for_age(age)
        st = latest_by_partner.get(u.id)
        u_401k = st.ytd_pretax_401k_minor if st else 0
        u_er = st.ytd_employer_401k_match_minor if st else 0
        u_at = st.ytd_aftertax_401k_minor if st else 0
        has_401k = (u_401k > 0 or u_at > 0 or u_er > 0)
        u_mega_target = max(0, lim_415c - u_401k - u_er) if has_401k else 0

        target_401k += lim_402g
        target_mega += u_mega_target
        target_ira += lim_ira

        breakdown_401k.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": lim_402g,
                "contributed_minor": u_401k,
                "eligible": True,
                "note": "SECURE 2.0 Super Catch-Up (ages 60–63)" if 60 <= age <= 63 else ("Age 50+ Catch-Up" if age >= 50 else "Standard 402(g) limit"),
            }
        )
        breakdown_mega.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": u_mega_target,
                "contributed_minor": u_at,
                "eligible": has_401k,
                "note": (
                    f"415(c) ${lim_415c // 100:,} − 401(k) − match"
                    if has_401k
                    else "No 401(k) paystub detected (excluded from Mega Backdoor headroom)"
                ),
            }
        )
        breakdown_ira.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "age": age,
                "limit_minor": lim_ira,
                "contributed_minor": 0,
                "eligible": True,
                "note": "Age 50+ IRA Catch-Up" if age >= 50 else "Standard IRA limit",
            }
        )

    target_hsa = 875_000 if (scope == "household" and len(users) >= 2) else 440_000

    deps_count = len(list(db.scalars(select(HouseholdDependent).where(HouseholdDependent.household_id == ctx.household_id))))
    target_529 = max(1, deps_count) * 1_900_000

    goals: list[dict[str, Any]] = [
        _goal_dto(
            gid=f"goal-401k-{year}",
            key="401k_pretax",
            title="401(k) Pre-Tax Contribution",
            category="retirement",
            target_minor=target_401k,
            contributed_minor=total_401k,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_401k,
        ),
        _goal_dto(
            gid=f"goal-mega-backdoor-{year}",
            key="mega_backdoor",
            title="Mega Backdoor Roth (After-Tax 401k)",
            category="retirement",
            target_minor=target_mega,
            contributed_minor=total_aftertax_401k,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_mega,
        ),
        _goal_dto(
            gid=f"goal-hsa-{year}",
            key="hsa",
            title="HSA Contribution Limit",
            category="retirement",
            target_minor=target_hsa,
            contributed_minor=total_hsa,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
        ),
        _goal_dto(
            gid=f"goal-ira-{year}",
            key="ira",
            title="Traditional / Backdoor Roth IRA",
            category="retirement",
            target_minor=target_ira,
            contributed_minor=0,
            is_auto_fed=False,
            is_custom=False,
            months_left=months_left,
            member_breakdown=breakdown_ira,
        ),
        _goal_dto(
            gid=f"goal-529-{year}",
            key="529",
            title="529 Education Savings",
            category="education",
            target_minor=target_529,
            contributed_minor=total_529,
            is_auto_fed=True,
            is_custom=False,
            months_left=months_left,
        ),
    ]

    custom_rows = list(
        db.scalars(
            select(AnnualGoalRecord)
            .where(and_(_scope_cond(AnnualGoalRecord, ctx, scope), AnnualGoalRecord.year == year))
            .order_by(AnnualGoalRecord.created_at.asc())
        )
    )
    for g in custom_rows:
        goals.append(
            _goal_dto(
                gid=g.id,
                key="custom",
                title=g.title,
                category=g.category,
                target_minor=g.target_minor,
                contributed_minor=g.contributed_minor,
                is_auto_fed=False,
                is_custom=True,
                months_left=months_left,
            )
        )

    return {"year": year, "scope": scope, "goals": goals}


def create_annual_goal(
    db: Session,
    ctx: ViewerContext,
    *,
    title: str,
    year: int,
    target_minor: int,
    contributed_minor: int = 0,
    category: str = "custom",
    visibility: str = "household",
) -> dict[str, Any]:
    vis = visibility if visibility in ("household", "private") else "household"
    rec = AnnualGoalRecord(
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        year=year,
        title=title.strip()[:200],
        category=category,
        target_minor=target_minor,
        contributed_minor=contributed_minor,
        visibility=vis,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    today = date.today()
    months_left = max(1, 13 - today.month) if year == today.year else 12
    return _goal_dto(
        gid=rec.id,
        key="custom",
        title=rec.title,
        category=rec.category,
        target_minor=rec.target_minor,
        contributed_minor=rec.contributed_minor,
        is_auto_fed=False,
        is_custom=True,
        months_left=months_left,
    )


def update_annual_goal(
    db: Session,
    ctx: ViewerContext,
    goal_id: str,
    *,
    add_contribution_minor: int | None = None,
    target_minor: int | None = None,
    contributed_minor: int | None = None,
) -> dict[str, Any]:
    rec = db.scalar(
        select(AnnualGoalRecord).where(
            and_(
                AnnualGoalRecord.id == goal_id,
                AnnualGoalRecord.household_id == ctx.household_id,
                or_(AnnualGoalRecord.visibility == "household", AnnualGoalRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if rec is None:
        raise ApiError("NOT_FOUND", "Annual goal not found.", status_code=404)
    if rec.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the goal owner may update this goal.", status_code=403)
    if add_contribution_minor is not None:
        rec.contributed_minor = max(0, rec.contributed_minor + add_contribution_minor)
    if contributed_minor is not None:
        rec.contributed_minor = max(0, contributed_minor)
    if target_minor is not None:
        rec.target_minor = max(0, target_minor)
    rec.updated_at = datetime.now(UTC).isoformat()
    db.commit()
    db.refresh(rec)
    today = date.today()
    months_left = max(1, 13 - today.month) if rec.year == today.year else 12
    return _goal_dto(
        gid=rec.id,
        key="custom",
        title=rec.title,
        category=rec.category,
        target_minor=rec.target_minor,
        contributed_minor=rec.contributed_minor,
        is_auto_fed=False,
        is_custom=True,
        months_left=months_left,
    )


def delete_annual_goal(db: Session, ctx: ViewerContext, goal_id: str) -> dict[str, Any]:
    if goal_id.startswith("goal-"):
        raise ApiError("VALIDATION_ERROR", "System statutory goals cannot be deleted.", status_code=400)
    rec = db.scalar(
        select(AnnualGoalRecord).where(
            and_(
                AnnualGoalRecord.id == goal_id,
                AnnualGoalRecord.household_id == ctx.household_id,
                or_(AnnualGoalRecord.visibility == "household", AnnualGoalRecord.owner_user_id == ctx.user_id),
            )
        )
    )
    if rec is None:
        raise ApiError("NOT_FOUND", "Annual goal not found.", status_code=404)
    if rec.owner_user_id != ctx.user_id:
        raise ApiError("FORBIDDEN", "Only the goal owner may delete this goal.", status_code=403)
    db.delete(rec)
    db.commit()
    return {"deleted": True, "id": goal_id}


# ---------------------------------------------------------------------------
# 3. Insurance & Estate Readiness
# ---------------------------------------------------------------------------

