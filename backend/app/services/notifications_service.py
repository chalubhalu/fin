"""Top-Bar Notifications Center with intelligent exponential backoff, capping & recurrence (v3.9.2)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, UTC
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, NotificationState, utc_now_iso
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt, validate_scope
from app.errors import ApiError
from app.services.analytics.shared import is_account_stale
from app.services.llm_provider import llm_manager
from app.services.pending_actions_service import get_pending_actions

CAP_LIMIT = 8
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
VALID_DISMISS_MODES = ("smart", "snooze_7d", "mute")


def _backoff_days(notif_key: str, category: str, dismiss_count: int, *, is_connected_stale: bool = False) -> int | None:
    """Return snooze duration in days for smart backoff, or None when auto-muted (dismiss_count >= 3)."""
    if dismiss_count >= 3:
        return None
    is_urgent = (
        notif_key.startswith("mfa_required:")
        or notif_key.startswith("sync_error:")
        or notif_key == "local_ai_down"
        or category == "ai"
    )
    if is_urgent:
        return 1 if dismiss_count == 1 else 3
    if is_connected_stale or category == "sync":
        return 3 if dismiss_count == 1 else 7
    return 14 if dismiss_count == 1 else 30


def _recurrence_hint(notif_key: str, category: str, dismiss_count: int, *, is_connected_stale: bool = False) -> str:
    next_days = _backoff_days(notif_key, category, dismiss_count + 1, is_connected_stale=is_connected_stale)
    if next_days is None:
        return "Next dismissal auto-mutes (resurfaces if severity escalates)"
    return f"Snoozes {next_days}d · auto-mutes after 3 dismissals"


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except Exception:
        return None


def _collect_live_notifications(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
) -> list[dict[str, Any]]:
    """Aggregate live, read-only scoped notifications across accounts, Local AI, and pending actions."""
    items: list[dict[str, Any]] = []
    now = datetime.now(UTC)

    accounts = [
        a
        for a in db.scalars(scoped_accounts_stmt(ctx, scope))
        if a.is_active is not False and not a.is_hidden
    ]
    for acc in accounts:
        health = str(acc.sync_health or "manual").strip().lower()
        is_connected = bool(acc.connection_id)
        if health == "mfa_required":
            items.append(
                {
                    "key": f"mfa_required:{acc.id}",
                    "category": "sync",
                    "severity": "high",
                    "title": f"{acc.name} needs re-authentication",
                    "detail": f"{acc.name} requires multi-factor authentication to resume syncing.",
                    "cta_label": "Review Accounts",
                    "cta_route": f"/accounts/{acc.id}",
                    "cta_action": "navigate",
                    "fingerprint": f"mfa_required:high:{acc.id}",
                    "_is_connected_stale": True,
                }
            )
        elif health == "error":
            items.append(
                {
                    "key": f"sync_error:{acc.id}",
                    "category": "sync",
                    "severity": "high",
                    "title": f"{acc.name} sync error",
                    "detail": f"{acc.name} encountered a sync error and may have outdated balances.",
                    "cta_label": "Review Accounts",
                    "cta_route": f"/accounts/{acc.id}",
                    "cta_action": "navigate",
                    "fingerprint": f"sync_error:high:{acc.id}",
                    "_is_connected_stale": True,
                }
            )
        elif is_account_stale(acc, now=now):
            items.append(
                {
                    "key": f"stale_account:{acc.id}",
                    "category": "sync" if is_connected else "accounts",
                    "severity": "medium" if is_connected else "low",
                    "title": f"{acc.name} balance is stale",
                    "detail": f"{acc.name} has stale balances or pending updates.",
                    "cta_label": "Review Accounts",
                    "cta_route": f"/accounts/{acc.id}",
                    "cta_action": "navigate",
                    "fingerprint": f"stale:{health}:{acc.id}",
                    "_is_connected_stale": is_connected,
                }
            )

    if llm_manager.last_error:
        items.append(
            {
                "key": "local_ai_down",
                "category": "ai",
                "severity": "high",
                "title": "Local AI inference unavailable",
                "detail": llm_manager.last_error,
                "cta_label": "Restart Local AI",
                "cta_route": "settings",
                "cta_action": "restart_ollama",
                "fingerprint": f"ai_down:{llm_manager.last_error[:64]}",
                "_is_connected_stale": False,
            }
        )

    try:
        pending = get_pending_actions(db, ctx, scope=scope)
        for act in (pending.get("actions") or []):
            sev = str(act.get("severity") or "medium").lower()
            if sev != "high":
                continue
            aid = str(act.get("id") or "")
            if not aid:
                continue
            doc_id = str(act.get("document_id") or "").strip()
            if doc_id:
                route = f"/documents/{doc_id}"
            else:
                route = str(act.get("action_route") or "documents").lstrip("/") or "documents"
            items.append(
                {
                    "key": f"pending_action:{aid}",
                    "category": "actions",
                    "severity": "high",
                    "title": str(act.get("title") or "Pending financial action"),
                    "detail": str(act.get("description") or act.get("summary") or "Action needed in your vault."),
                    "cta_label": str(act.get("action_label") or "Review"),
                    "cta_route": route,
                    "cta_action": "navigate",
                    "fingerprint": f"pending:{aid}:high",
                    "_is_connected_stale": False,
                }
            )
    except Exception:
        pass

    try:
        from app.services.tax_service import list_filed_tax_returns

        filed_returns = list_filed_tax_returns(db, ctx, scope=scope)
        for fr in filed_returns:
            warns = fr.get("validation_warnings") or []
            if not warns:
                continue
            yr = int(fr.get("tax_year") or 0)
            codes = ",".join(sorted(str(w.get("code") or "") for w in warns if isinstance(w, dict)))
            first_msg = str((warns[0] or {}).get("message") or "Filed tax return failed an RSI validation invariant.")
            items.append(
                {
                    "key": f"tax_return_rsi:{yr}",
                    "category": "tax",
                    "severity": "high",
                    "title": f"{yr} filed tax return validation alert",
                    "detail": first_msg,
                    "cta_label": f"Review {yr} Return",
                    "cta_route": f"/tax/{yr}",
                    "cta_action": "navigate",
                    "fingerprint": f"tax_return_rsi:{yr}:{codes[:80]}",
                    "_is_connected_stale": False,
                }
            )
    except Exception:
        pass

    try:
        from app.services.finance_audit_service import read_last_account_qa_summary

        qa_sum = read_last_account_qa_summary()
        if qa_sum and int(qa_sum.get("fail_count") or 0) > 0:
            fail_n = int(qa_sum.get("fail_count") or 0)
            fail_ids = ",".join(
                str(c.get("check_id") or "")
                for c in (qa_sum.get("non_pass_checks") or [])
                if str(c.get("status") or "") == "fail"
            )
            items.append(
                {
                    "key": "account_qa_fail",
                    "category": "system",
                    "severity": "high",
                    "title": f"Account QA detected {fail_n} failing check(s)",
                    "detail": f"Continuous Self-QA flagged failing invariant(s): {fail_ids or 'see Account QA'}.",
                    "cta_label": "Run Account QA",
                    "cta_route": "/settings#finance-audit",
                    "cta_action": "navigate",
                    "fingerprint": f"account_qa_fail:{fail_n}:{fail_ids[:80]}",
                    "_is_connected_stale": False,
                }
            )
    except Exception:
        pass

    return items


def list_notifications(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType = "household",
    include_snoozed: bool = True,
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    now = datetime.now(UTC)

    live_items = _collect_live_notifications(db, ctx, valid_scope)
    state_rows = list(
        db.scalars(
            select(NotificationState).where(
                and_(
                    NotificationState.household_id == ctx.household_id,
                    NotificationState.user_id == ctx.user_id,
                )
            )
        )
    )
    states_by_key = {row.notif_key: row for row in state_rows}

    active_list: list[dict[str, Any]] = []
    snoozed_list: list[dict[str, Any]] = []

    for item in live_items:
        key = item["key"]
        is_conn = bool(item.pop("_is_connected_stale", False))
        st = states_by_key.get(key)
        dismiss_count = int(st.dismiss_count) if st is not None else 0
        state_str = "active"
        snooze_until: str | None = None

        if st is not None:
            # Escalation resurfacing: if fingerprint materially changed, resurface immediately as active
            escalated = bool(st.last_fingerprint and st.last_fingerprint != item["fingerprint"])
            if not escalated:
                if st.muted_permanently:
                    state_str = "muted"
                elif st.snooze_until:
                    until_dt = _parse_iso(st.snooze_until)
                    if until_dt is not None and until_dt > now:
                        state_str = "snoozed"
                        snooze_until = st.snooze_until

        dto = {
            **item,
            "dismiss_count": dismiss_count,
            "state": state_str,
            "snooze_until": snooze_until,
            "recurrence_hint": _recurrence_hint(key, item["category"], dismiss_count, is_connected_stale=is_conn),
        }
        if state_str == "active":
            active_list.append(dto)
        else:
            snoozed_list.append(dto)

    active_list.sort(key=lambda x: (_SEVERITY_ORDER.get(x["severity"], 9), x["key"]))
    snoozed_list.sort(key=lambda x: (_SEVERITY_ORDER.get(x["severity"], 9), x["key"]))

    unread_count = len(active_list)
    snoozed_count = len(snoozed_list)
    capped_active = active_list[:CAP_LIMIT]
    combined = capped_active + (snoozed_list if include_snoozed else [])

    return {
        "unread_count": unread_count,
        "snoozed_count": snoozed_count,
        "cap_limit": CAP_LIMIT,
        "notifications": combined,
    }


def dismiss_notification(
    db: Session,
    ctx: ViewerContext,
    notif_key: str,
    *,
    mode: str = "smart",
    fingerprint: str | None = None,
    category: str | None = None,
) -> dict[str, Any]:
    clean_key = (notif_key or "").strip()[:160]
    if not clean_key:
        raise ApiError("VALIDATION_ERROR", "Notification key is required.", status_code=422)
    clean_mode = (mode or "smart").strip().lower()
    if clean_mode not in VALID_DISMISS_MODES:
        raise ApiError("VALIDATION_ERROR", f"Invalid dismiss mode: {mode!r}", status_code=422)

    now = datetime.now(UTC)
    now_iso = now.isoformat()

    st = db.scalar(
        select(NotificationState).where(
            and_(
                NotificationState.household_id == ctx.household_id,
                NotificationState.user_id == ctx.user_id,
                NotificationState.notif_key == clean_key,
            )
        )
    )
    inferred_cat = (category or "").strip().lower() or (
        "ai"
        if clean_key == "local_ai_down"
        else ("sync" if clean_key.startswith(("mfa_required:", "sync_error:")) else ("actions" if clean_key.startswith("pending_action:") else "accounts"))
    )

    if st is None:
        st = NotificationState(
            household_id=ctx.household_id,
            user_id=ctx.user_id,
            notif_key=clean_key,
            category=inferred_cat,
            dismiss_count=0,
            muted_permanently=False,
            snooze_until=None,
            last_fingerprint=fingerprint,
            last_dismissed_at=now_iso,
            created_at=now_iso,
            updated_at=now_iso,
        )
        db.add(st)

    if category:
        st.category = inferred_cat
    if fingerprint:
        st.last_fingerprint = fingerprint[:120]

    st.dismiss_count = int(st.dismiss_count or 0) + 1
    st.last_dismissed_at = now_iso
    st.updated_at = now_iso

    if clean_mode == "mute":
        st.muted_permanently = True
        st.snooze_until = None
        state_out = "muted"
        message = "Muted permanently (will resurface only if severity escalates)."
    elif clean_mode == "snooze_7d":
        st.muted_permanently = False
        st.snooze_until = (now + timedelta(days=7)).isoformat()
        state_out = "snoozed"
        message = "Snoozed for 7 days."
    else:
        days = _backoff_days(clean_key, st.category, st.dismiss_count, is_connected_stale=(st.category == "sync"))
        if days is None:
            st.muted_permanently = True
            st.snooze_until = None
            state_out = "muted"
            message = "Auto-muted after 3 dismissals (resurfaces if severity escalates)."
        else:
            st.muted_permanently = False
            st.snooze_until = (now + timedelta(days=days)).isoformat()
            state_out = "snoozed"
            message = f"Snoozed for {days} day{'s' if days != 1 else ''}."

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="notification.dismiss",
            target_type="notification",
            target_id=clean_key[:64],
            metadata_json=json.dumps({"mode": clean_mode, "state": state_out, "dismiss_count": st.dismiss_count}),
        )
    )
    db.commit()

    return {
        "key": clean_key,
        "state": state_out,
        "dismiss_count": st.dismiss_count,
        "snooze_until": st.snooze_until,
        "message": message,
    }


def restore_notification(db: Session, ctx: ViewerContext, notif_key: str) -> dict[str, Any]:
    clean_key = (notif_key or "").strip()[:160]
    st = db.scalar(
        select(NotificationState).where(
            and_(
                NotificationState.household_id == ctx.household_id,
                NotificationState.user_id == ctx.user_id,
                NotificationState.notif_key == clean_key,
            )
        )
    )
    if st is not None:
        st.dismiss_count = 0
        st.muted_permanently = False
        st.snooze_until = None
        st.updated_at = utc_now_iso()

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="notification.restore",
            target_type="notification",
            target_id=clean_key[:64],
            metadata_json="{}",
        )
    )
    db.commit()
    return {"key": clean_key, "restored": True}


def dismiss_all_notifications(db: Session, ctx: ViewerContext, keys: list[str]) -> dict[str, Any]:
    count = 0
    for key in keys:
        if key and key.strip():
            dismiss_notification(db, ctx, key.strip(), mode="smart")
            count += 1
    return {"dismissed": count}
