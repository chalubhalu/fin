"""Pending Actions & Household Completeness Expectation Validator (v1.2.0)."""

from __future__ import annotations

import json
from datetime import date, UTC
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AdvisorDismissal,
    AuditLog,
    HouseholdDependent,
    PaystubSnapshot,
    TaxProfile,
    User,
    VaultDocument,
)
from app.db.repository import ScopeType, ViewerContext
from app.services.cashflow_service import get_cashflow_model
from app.services.rag_service import _scoped_documents_stmt

_HOUSING_RE_TERMS = ("housing", "rent", "mortgage", "hoa", "lease")
_CHILDCARE_RE_TERMS = ("childcare", "daycare", "tuition", "school", "preschool", "nanny", "529", "dependent", "child")


def _filed_tax_years(db: Session, ctx: ViewerContext) -> set[int]:
    """Return set of tax years covered by visible tax return VaultDocuments (upgrading v1 packets if needed)."""
    from sqlalchemy import or_
    from app.db.models import VaultDocument
    from app.services.rag_service import ensure_tax_packet_parsed

    years: set[int] = set()
    docs = list(
        db.scalars(
            select(VaultDocument).where(
                and_(
                    VaultDocument.household_id == ctx.household_id,
                    or_(
                        VaultDocument.category == "tax_returns",
                        VaultDocument.filename.ilike("%tax%"),
                        VaultDocument.filename.ilike("%1040%"),
                        VaultDocument.filename.ilike("%540%"),
                        VaultDocument.title.ilike("%tax%"),
                        VaultDocument.title.ilike("%1040%"),
                        VaultDocument.title.ilike("%540%"),
                    ),
                    or_(VaultDocument.owner_user_id == ctx.user_id, VaultDocument.visibility == "household"),
                )
            )
        )
    )
    for d in docs:
        pkt = ensure_tax_packet_parsed(db, d, commit=True)
        yr = pkt.get("tax_year")
        if not yr:
            continue
        if d.category == "tax_returns" or any(
            s.get("form_type") in ("Form 1040", "CA Form 540") for s in pkt.get("sub_documents", [])
        ):
            years.add(int(yr))
    return years


def get_pending_actions(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    """Combine document clarifications and household completeness expectations, honoring dismissals and private isolation."""
    dismissed_ids = {
        row.rec_id[len("pending:") :]
        for row in db.scalars(
            select(AdvisorDismissal).where(
                and_(
                    AdvisorDismissal.household_id == ctx.household_id,
                    AdvisorDismissal.user_id == ctx.user_id,
                    AdvisorDismissal.rec_id.like("pending:%"),
                )
            )
        )
    }

    actions: list[dict[str, Any]] = []

    # 1. Document Clarifications (strictly scoped via _scoped_documents_stmt -> SEC-24..SEC-26)
    from app.services.rag_documents import is_estate_or_legal_document

    docs = list(db.scalars(_scoped_documents_stmt(ctx, scope).order_by(VaultDocument.created_at.desc())))
    for doc in docs:
        if doc.category == "other" or is_estate_or_legal_document(doc.filename, doc.title):
            continue
        if not doc.structured_summary_json:
            continue
        try:
            summary = json.loads(doc.structured_summary_json)
        except Exception:
            continue
        pipeline = summary.get("_pipeline") if isinstance(summary, dict) else None
        clarifications = pipeline.get("pending_clarifications", []) if isinstance(pipeline, dict) else []
        if isinstance(summary, dict) and summary.get("linked_account_id"):
            clarifications = [c for c in clarifications if "could not match" not in str(c).lower()]
        if not clarifications:
            continue
        action_id = f"clarify-{doc.id}"
        if action_id in dismissed_ids:
            continue
        actions.append(
            {
                "id": action_id,
                "kind": "clarification",
                "severity": "high",
                "title": f"Clarify '{doc.title}'",
                "description": str(clarifications[0]),
                "cta_label": "Review Document",
                "action_route": "/documents",
                "document_id": doc.id,
            }
        )

    # 2. Household Completeness Expectations (Housing, Living, Childcare, Partner Income, Sporadic)
    cf = get_cashflow_model(db, ctx, scope=scope)
    fixed_expenses = cf.get("fixed_expenses", [])
    everyday = cf.get("everyday_expenses", {})
    sporadic = cf.get("sporadic_buckets", [])
    income_streams = cf.get("income_streams", [])

    has_housing = any(
        int(fx.get("monthly_amount_minor", 0)) > 0
        and any(t in f"{fx.get('category', '')} {fx.get('name', '')}".lower() for t in _HOUSING_RE_TERMS)
        for fx in fixed_expenses
    )
    if not has_housing and "expect_housing" not in dismissed_ids:
        actions.append(
            {
                "id": "expect_housing",
                "kind": "expectation",
                "severity": "high",
                "title": "Add housing or rent expense",
                "description": "No rent, mortgage, or housing item found in Cashflow fixed expenses.",
                "cta_label": "Update Cashflow",
                "action_route": "/cashflow",
                "document_id": None,
            }
        )

    if int(everyday.get("typical_minor", 0)) <= 0 and "expect_living" not in dismissed_ids:
        actions.append(
            {
                "id": "expect_living",
                "kind": "expectation",
                "severity": "high",
                "title": "Add everyday living expenses",
                "description": "Groceries, dining, utilities, and everyday living costs are $0 in Cashflow.",
                "cta_label": "Update Cashflow",
                "action_route": "/cashflow",
                "document_id": None,
            }
        )

    deps_count = len(list(db.scalars(select(HouseholdDependent).where(HouseholdDependent.household_id == ctx.household_id))))
    if deps_count == 0:
        tax_prof = db.scalar(
            select(TaxProfile).where(TaxProfile.household_id == ctx.household_id).order_by(TaxProfile.tax_year.desc())
        )
        deps_count = tax_prof.dependents_count if tax_prof else 0

    if deps_count > 0:
        has_childcare = (
            any(
                int(fx.get("monthly_amount_minor", 0)) > 0
                and any(t in f"{fx.get('category', '')} {fx.get('name', '')}".lower() for t in _CHILDCARE_RE_TERMS)
                for fx in fixed_expenses
            )
            or any(
                int(cat.get("typical_minor", 0)) > 0
                and any(t in str(cat.get("name", "")).lower() for t in _CHILDCARE_RE_TERMS)
                for cat in everyday.get("categories", [])
            )
            or any(
                int(sp.get("annual_amount_minor", 0)) > 0
                and any(t in str(sp.get("name", "")).lower() for t in _CHILDCARE_RE_TERMS)
                for sp in sporadic
            )
        )
        if not has_childcare and "expect_childcare" not in dismissed_ids:
            actions.append(
                {
                    "id": "expect_childcare",
                    "kind": "expectation",
                    "severity": "medium",
                    "title": "Account for childcare or school expenses",
                    "description": f"Household lists {deps_count} dependent(s), but no childcare, daycare, or tuition expense is modeled.",
                    "cta_label": "Update Cashflow",
                    "action_route": "/cashflow",
                    "document_id": None,
                }
            )

    filed_years = _filed_tax_years(db, ctx)
    if scope == "household" and "expect_partner_income" not in dismissed_ids and date.today().year not in filed_years:
        users = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
        if len(users) >= 2:
            stub_owners = {s.partner_user_id for s in db.scalars(select(PaystubSnapshot).where(PaystubSnapshot.household_id == ctx.household_id))}
            stream_owners = {
                st.get("owner_user_id")
                for st in income_streams
                if int(st.get("monthly_equivalent_minor", 0)) > 0 and st.get("owner_user_id")
            }
            missing_partners = [u.display_name for u in users if u.id not in stub_owners and u.id not in stream_owners]
            if missing_partners:
                actions.append(
                    {
                        "id": "expect_partner_income",
                        "kind": "expectation",
                        "severity": "medium",
                        "title": f"Add income or paystub for {', '.join(missing_partners)}",
                        "description": "Upload a partner paystub/W-2 in Documents or dismiss if this is a single-income household.",
                        "cta_label": "Upload Paystub",
                        "action_route": "/documents",
                        "document_id": None,
                    }
                )

    if len(sporadic) == 0 and "expect_sporadic" not in dismissed_ids:
        actions.append(
            {
                "id": "expect_sporadic",
                "kind": "expectation",
                "severity": "medium",
                "title": "Add sporadic or annual reserve buckets",
                "description": "Include annual travel, home/auto maintenance, or insurance reserves in Cashflow.",
                "cta_label": "Update Cashflow",
                "action_route": "/cashflow",
                "document_id": None,
            }
        )

    return {"scope": scope, "actions": actions}


def dismiss_pending_action(db: Session, ctx: ViewerContext, action_id: str) -> dict[str, Any]:
    key = f"pending:{action_id}"[:120]
    existing = db.scalar(
        select(AdvisorDismissal).where(
            and_(
                AdvisorDismissal.household_id == ctx.household_id,
                AdvisorDismissal.user_id == ctx.user_id,
                AdvisorDismissal.rec_id == key,
            )
        )
    )
    if existing is None:
        db.add(AdvisorDismissal(household_id=ctx.household_id, user_id=ctx.user_id, rec_id=key))
        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="pending_action.dismiss",
                target_type="pending_action",
                target_id=action_id[:64],
                metadata_json="{}",
            )
        )
        db.commit()
    return {"dismissed": True, "id": action_id}


def _compute_completion(tasks: list[dict[str, Any]]) -> tuple[int, int, int]:
    total = len(tasks)
    completed = sum(1 for t in tasks if t["status"] == "completed")
    bps = round((completed / total) * 10000) if total > 0 else 10000
    return completed, total, bps


def get_member_checklist(
    db: Session,
    ctx: ViewerContext,
    *,
    member_id: str | None = None,
) -> dict[str, Any]:
    """Build per-profile + shared household actionable checklists from real profile gaps and custom tasks."""
    from datetime import date
    from app.db.models import (
        ChecklistTaskState,
        CreditReportAccount,
        CreditScoreRecord,
        CustomChecklistTask,
        InstitutionConnection,
    )
    from app.services.portfolio_math import compute_realtime_net_worth

    year = date.today().year
    users = list(db.scalars(select(User).where(User.household_id == ctx.household_id).order_by(User.created_at.asc())))
    states_raw = list(
        db.scalars(select(ChecklistTaskState).where(ChecklistTaskState.household_id == ctx.household_id))
    )
    # Index by task_key (and user_id, task_key)
    state_by_key: dict[str, ChecklistTaskState] = {}
    for st in states_raw:
        state_by_key[st.task_key] = st

    all_tasks: list[dict[str, Any]] = []

    def _apply_state(
        *,
        task_key: str,
        owner_user_id: str | None,
        owner_display_name: str,
        title: str,
        description: str,
        category: str,
        task_type: str,
        action_route: str | None,
        is_custom: bool = False,
        default_status: str = "pending",
        due_date: str | None = None,
        priority: str = "normal",
    ) -> None:
        st = state_by_key.get(task_key)
        all_tasks.append(
            {
                "task_key": task_key,
                "owner_user_id": owner_user_id,
                "owner_display_name": owner_display_name,
                "owner_name": owner_display_name,
                "title": title,
                "description": description,
                "category": category,
                "task_type": task_type,
                "priority": priority,
                "status": st.status if st else default_status,
                "decision_value": st.decision_value if st else None,
                "user_note": st.user_note if st else None,
                "action_route": action_route,
                "is_custom": is_custom,
                "due_date": due_date,
            }
        )

    # Per-member auto-generated gap tasks
    stubs_yr = list(
        db.scalars(
            select(PaystubSnapshot).where(
                and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == year)
            )
        )
    )
    stub_users = {s.partner_user_id for s in stubs_yr}
    scores_all = list(db.scalars(select(CreditScoreRecord).where(CreditScoreRecord.household_id == ctx.household_id)))
    score_users = {s.user_id for s in scores_all}
    unlinked_tl = list(
        db.scalars(
            select(CreditReportAccount).where(
                and_(
                    CreditReportAccount.household_id == ctx.household_id,
                    CreditReportAccount.dismissed_as_duplicate.is_(False),
                    CreditReportAccount.linked_account_id.is_(None),
                    CreditReportAccount.status == "open",
                )
            )
        )
    )

    filed_years = _filed_tax_years(db, ctx)
    for u in users:
        if u.birth_year is None:
            _apply_state(
                task_key=f"profile-birth-year-{u.id}",
                owner_user_id=u.id,
                owner_display_name=u.display_name,
                title=f"Verify Birth Year for {u.display_name}",
                description="Set birth year so age-aware IRS 401(k) catch-up (50+) and SECURE 2.0 super catch-up (60–63) limits apply accurately.",
                category="profile",
                task_type="verify",
                action_route="/settings",
            )
        if u.id not in stub_users and year not in filed_years:
            _apply_state(
                task_key=f"upload-ytd-paystub-{year}-{u.id}",
                owner_user_id=u.id,
                owner_display_name=u.display_name,
                title=f"Upload {year} YTD Pay Summary for {u.display_name}",
                description="Upload latest UKG/payroll YTD summary to populate 401(k), RSU, HSA, and tax-rate modeling.",
                category="documents",
                task_type="input",
                action_route="/documents",
            )
        if u.id not in score_users:
            _apply_state(
                task_key=f"log-credit-score-{u.id}",
                owner_user_id=u.id,
                owner_display_name=u.display_name,
                title=f"Log Multi-Bureau Credit Scores for {u.display_name}",
                description="Record Experian, Equifax, and TransUnion scores to track composite credit health.",
                category="credit",
                task_type="input",
                action_route="/credit",
            )

    # Shared / household & per-account Net Worth circuit-breaker anomaly Action Items
    rt_nw = compute_realtime_net_worth(db, ctx, "household")
    user_name_map = {u.id: u.display_name for u in users}
    from app.db.models import Account

    anom_acc_ids = [a["account_id"] for a in rt_nw.get("crash_anomalies", [])]
    anom_acc_owners = (
        {a.id: a.owner_user_id for a in db.scalars(select(Account).where(Account.id.in_(anom_acc_ids)))}
        if anom_acc_ids
        else {}
    )
    for anom in rt_nw.get("crash_anomalies", []):
        aid = anom["account_id"]
        owner_uid = anom_acc_owners.get(aid)
        prev_usd = f"${anom['previous_balance_minor'] / 100:,.2f}"
        rep_usd = f"${anom['reported_balance_minor'] / 100:,.2f}"
        drop_usd = f"${abs(anom['drop_minor']) / 100:,.2f}"
        _apply_state(
            task_key=f"nw-anomaly-{aid}",
            owner_user_id=owner_uid,
            owner_display_name=user_name_map.get(owner_uid, "Household") if owner_uid else "Household",
            title=f"Confirm Balance Anomaly: {anom['account_name']}",
            description=f"{anom['account_name']} dropped by {drop_usd} ({prev_usd} -> {rep_usd}) with no matching transaction.",
            category="net_worth",
            task_type="decision",
            action_route="/overview",
            priority="high",
        )

    if rt_nw.get("untracked_accounts"):
        _apply_state(
            task_key="review-constant-untracked-portfolios",
            owner_user_id=None,
            owner_display_name="Household",
            title=f"Review {len(rt_nw['untracked_accounts'])} Constant-Value Portfolio(s)",
            description="These investment/retirement accounts have no live holdings and are held constant; upload statements or holdings.",
            category="portfolio",
            task_type="verify",
            action_route="/accounts",
        )

    my529_broken = [
        c
        for c in db.scalars(
            select(InstitutionConnection).where(
                and_(
                    InstitutionConnection.household_id == ctx.household_id,
                    InstitutionConnection.connector_type == "plaid",
                    InstitutionConnection.status.in_(("error", "needs_reauth")),
                )
            )
        )
        if "my529" in f"{c.institution_id or ''} {c.display_name or ''}".lower()
        or "utah educational" in f"{c.institution_id or ''} {c.display_name or ''}".lower()
    ]
    if my529_broken:
        _apply_state(
            task_key=f"resolve-my529-plaid-{my529_broken[0].id}",
            owner_user_id=None,
            owner_display_name="Household",
            title="Resolve my529 Plaid Connection (Update Mode or Statement Mode)",
            description="my529 uses non-OAuth 2FA that expires periodically; choose Plaid Update Mode or 1-click Switch to Statement Mode.",
            category="accounts",
            task_type="decision",
            action_route="/accounts",
        )

    if unlinked_tl:
        _apply_state(
            task_key="link-credit-bureau-accounts",
            owner_user_id=None,
            owner_display_name="Household",
            title=f"Link or Create {len(unlinked_tl)} Unlinked Credit Report Account(s)",
            description="Match newly reported credit tradelines to existing accounts or create them in 1 click.",
            category="credit",
            task_type="decision",
            action_route="/credit",
        )

    if rt_nw.get("net_worth_minor", 0) >= 100_000_000:
        _apply_state(
            task_key="hnw-concentration-umbrella-review",
            owner_user_id=None,
            owner_display_name="Household",
            title="Review HNW Concentration & Umbrella Coverage (>= 1x Net Worth)",
            description="Evaluate single-stock concentration (>15%), DAF appreciated gifting, and personal umbrella liability coverage.",
            category="advisor",
            task_type="decision",
            action_route="/advisor",
        )

    # Custom tasks
    user_name_map = {u.id: u.display_name for u in users}
    custom_rows = list(
        db.scalars(
            select(CustomChecklistTask)
            .where(CustomChecklistTask.household_id == ctx.household_id)
            .order_by(CustomChecklistTask.created_at.desc())
        )
    )
    for ct in custom_rows:
        _apply_state(
            task_key=f"custom-{ct.id}",
            owner_user_id=ct.owner_user_id,
            owner_display_name=user_name_map.get(ct.owner_user_id, "Household") if ct.owner_user_id else "Household",
            title=ct.title,
            description=ct.description,
            category=ct.category,
            task_type=ct.task_type,
            action_route=ct.action_route,
            is_custom=True,
            default_status=ct.status,
            due_date=ct.due_date,
        )

    # Member summary list
    members_summary: list[dict[str, Any]] = []
    for u in users:
        u_tasks = [t for t in all_tasks if t["owner_user_id"] == u.id]
        comp, tot, bps = _compute_completion(u_tasks)
        members_summary.append(
            {
                "user_id": u.id,
                "display_name": u.display_name,
                "completed_count": comp,
                "total_count": tot,
                "completion_bps": bps,
            }
        )

    if member_id == "household":
        filtered_tasks = [t for t in all_tasks if t["owner_user_id"] is None]
    elif member_id:
        filtered_tasks = [t for t in all_tasks if t["owner_user_id"] in (member_id, None)]
    else:
        filtered_tasks = all_tasks

    comp_cnt, tot_cnt, comp_bps = _compute_completion(filtered_tasks)
    pending_cnt = sum(1 for t in filtered_tasks if t["status"] == "pending")
    return {
        "member_id": member_id,
        "completed_count": comp_cnt,
        "pending_count": pending_cnt,
        "total_count": tot_cnt,
        "completion_bps": comp_bps,
        "members": members_summary,
        "tasks": filtered_tasks,
        "items": filtered_tasks,
    }


def update_checklist_task_status(
    db: Session,
    ctx: ViewerContext,
    task_key: str,
    *,
    status: str,
    decision_value: str | None = None,
    user_note: str | None = None,
) -> dict[str, Any]:
    from datetime import datetime
    from app.db.models import ChecklistTaskState, CustomChecklistTask
    from app.errors import ApiError

    if status not in ("pending", "completed", "snoozed", "dismissed"):
        raise ApiError("VALIDATION_ERROR", f"Invalid checklist status: {status}", status_code=400)

    now_iso = datetime.now(UTC).isoformat()
    st = db.scalar(
        select(ChecklistTaskState).where(
            and_(
                ChecklistTaskState.household_id == ctx.household_id,
                ChecklistTaskState.task_key == task_key,
            )
        )
    )
    if st is None:
        st = ChecklistTaskState(
            household_id=ctx.household_id,
            user_id=ctx.user_id,
            task_key=task_key[:120],
            status=status,
            decision_value=decision_value[:160] if decision_value else None,
            user_note=user_note,
            updated_at=now_iso,
        )
        db.add(st)
    else:
        st.status = status
        if decision_value is not None:
            st.decision_value = decision_value[:160]
        if user_note is not None:
            st.user_note = user_note
        st.updated_at = now_iso

    if task_key.startswith("custom-"):
        cid = task_key[len("custom-") :]
        ct = db.scalar(
            select(CustomChecklistTask).where(
                and_(CustomChecklistTask.id == cid, CustomChecklistTask.household_id == ctx.household_id)
            )
        )
        if ct is not None:
            ct.status = status

    db.commit()
    return {
        "task_key": task_key,
        "status": st.status,
        "decision_value": st.decision_value,
        "user_note": st.user_note,
        "updated_at": st.updated_at,
    }


def create_custom_checklist_task(
    db: Session,
    ctx: ViewerContext,
    *,
    title: str,
    description: str = "",
    category: str = "general",
    task_type: str = "verify",
    owner_user_id: str | None = None,
    due_date: str | None = None,
    action_route: str | None = None,
) -> dict[str, Any]:
    from app.db.models import CustomChecklistTask

    rec = CustomChecklistTask(
        household_id=ctx.household_id,
        owner_user_id=owner_user_id,
        title=title.strip()[:200],
        description=description.strip(),
        category=category[:40],
        task_type=task_type if task_type in ("verify", "input", "decision") else "verify",
        status="pending",
        due_date=due_date,
        action_route=action_route,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "task_key": f"custom-{rec.id}",
        "owner_user_id": rec.owner_user_id,
        "title": rec.title,
        "description": rec.description,
        "category": rec.category,
        "task_type": rec.task_type,
        "status": rec.status,
        "due_date": rec.due_date,
        "action_route": rec.action_route,
        "is_custom": True,
    }
