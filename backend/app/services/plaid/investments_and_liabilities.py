"""Plaid holdings, investment transactions, liabilities, and recurring stream sync helpers."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AccountLiabilityDetail,
    Category,
    Holding,
    PlaidRecurringStream,
    PortfolioStatement,
    Security,
    Transaction,
)
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.services.plaid_config import PlaidItemLoginRequired, PlaidTransport, _resolve_category, _to_minor
from app.services.portfolio_math import _is_equity_trade_text, _is_rsu_vest_text

_SEC_SUBTYPE_MAP = {
    "etf": "etf",
    "mutual fund": "mutual_fund",
    "common stock": "us_equity",
    "equity": "us_equity",
    "money market": "cash",
    "bond": "fixed_income",
    "treasury": "fixed_income",
}
_SEC_TYPE_MAP = {
    "equity": "us_equity",
    "etf": "etf",
    "mutual fund": "mutual_fund",
    "fixed income": "fixed_income",
    "cash": "cash",
}


def sync_plaid_holdings(
    *,
    db: Session,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    linked_accounts: dict[str, Account],
    accounts_updated: int,
    today_dt: date,
) -> dict[str, Any]:
    """Best-effort /investments/holdings/get sync returning status counters."""
    holdings_synced = 0
    investments_checked_empty = False
    investments_unsupported = False
    investments_consent_needed = False
    partial_mfa_notice = False
    try:
        inv_res = transport.post_json(
            creds["env"],
            "/investments/holdings/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
        )
        sec_by_plaid_id = {str(s["security_id"]): s for s in inv_res.get("securities", [])}
        for ph in inv_res.get("holdings", []):
            acc = linked_accounts.get(f"plaid:{ph['account_id']}")
            p_sec = sec_by_plaid_id.get(str(ph.get("security_id") or ""))
            if acc is None or p_sec is None:
                continue
            sym = str(p_sec.get("ticker_symbol") or p_sec.get("name") or "UNKNOWN")[:32].upper()
            sub_key = str(p_sec.get("subtype") or "").strip().lower()
            type_key = str(p_sec.get("type") or "").strip().lower()
            asset_cls = _SEC_SUBTYPE_MAP.get(sub_key) or _SEC_TYPE_MAP.get(type_key, "other")
            sec_row = db.scalar(select(Security).where(Security.symbol == sym))
            if sec_row is None:
                sec_row = Security(
                    symbol=sym,
                    name=str(p_sec.get("name") or sym)[:160],
                    asset_class=asset_cls,
                    currency="USD",
                )
                db.add(sec_row)
                db.flush()
            elif sec_row.asset_class == "other" and asset_cls != "other":
                sec_row.asset_class = asset_cls
            qty_str = str(ph.get("quantity") or "0")
            price_str = str(ph.get("institution_price") or "0")
            mv_minor = _to_minor(ph.get("institution_value"))
            if mv_minor <= 0:
                try:
                    computed = _to_minor(Decimal(qty_str) * Decimal(price_str))
                    if computed > 0:
                        mv_minor = computed
                except Exception:
                    pass
            cb_minor = _to_minor(ph.get("cost_basis")) if ph.get("cost_basis") is not None else None
            existing_h = db.scalar(
                select(Holding).where(and_(Holding.account_id == acc.id, Holding.security_id == sec_row.id))
            )
            if existing_h is None:
                db.add(
                    Holding(
                        account_id=acc.id,
                        security_id=sec_row.id,
                        quantity_decimal=qty_str,
                        unit_price_decimal=price_str,
                        market_value_minor=mv_minor,
                        cost_basis_minor=cb_minor,
                        as_of=today_dt.isoformat(),
                        quote_source="plaid",
                    )
                )
            else:
                existing_h.quantity_decimal = qty_str
                existing_h.unit_price_decimal = price_str
                existing_h.market_value_minor = mv_minor
                if cb_minor is not None:
                    existing_h.cost_basis_minor = cb_minor
                existing_h.as_of = today_dt.isoformat()
            holdings_synced += 1
        if holdings_synced == 0:
            investments_checked_empty = True
    except PlaidItemLoginRequired:
        if accounts_updated == 0:
            raise
        partial_mfa_notice = True
    except ApiError as exc:
        msg_up = (exc.message or "").upper()
        if "PRODUCTS_NOT_SUPPORTED" in msg_up or "NOT_SUPPORTED" in msg_up or "NO_INVESTMENT_ACCOUNTS" in msg_up:
            investments_unsupported = True
        elif "ADDITIONAL_CONSENT_REQUIRED" in msg_up or "CONSENT" in msg_up:
            investments_consent_needed = True

    return {
        "holdings_synced": holdings_synced,
        "investments_checked_empty": investments_checked_empty,
        "investments_unsupported": investments_unsupported,
        "investments_consent_needed": investments_consent_needed,
        "partial_mfa_notice": partial_mfa_notice,
    }


def sync_plaid_investment_txns(
    *,
    db: Session,
    ctx: ViewerContext,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    linked_accounts: dict[str, Account],
    cat_cache: dict[str, Category],
    accounts_updated: int,
    today_dt: date,
) -> dict[str, Any]:
    """Paginated /investments/transactions/get sync for trailing 180d contributions, RSUs & dividends."""
    inv_txns_raw = 0
    inv_txns_saved = 0
    inv_trades_skipped = 0
    inv_other_skipped = 0
    inv_txns_err: str | None = None
    investments_consent_needed = False
    partial_mfa_notice = False

    try:
        all_inv_txns: list[dict[str, Any]] = []
        inv_sec_by_id: dict[str, dict[str, Any]] = {}
        offset = 0
        for _page in range(10):
            inv_tx_res = transport.post_json(
                creds["env"],
                "/investments/transactions/get",
                {
                    "client_id": creds["client_id"],
                    "secret": creds["secret"],
                    "access_token": access_token,
                    "start_date": (today_dt - timedelta(days=180)).isoformat(),
                    "end_date": today_dt.isoformat(),
                    "options": {"count": 100, "offset": offset},
                },
            )
            for sec_obj in inv_tx_res.get("securities", []):
                if sec_obj.get("security_id"):
                    inv_sec_by_id[str(sec_obj["security_id"])] = sec_obj
            page_txns = list(inv_tx_res.get("investment_transactions", []))
            if not page_txns:
                break
            all_inv_txns.extend(page_txns)
            total_inv_txns = int(inv_tx_res.get("total_investment_transactions") or len(all_inv_txns))
            if len(all_inv_txns) >= total_inv_txns or len(all_inv_txns) >= 1000:
                break
            offset += len(page_txns)

        inv_txns_raw = len(all_inv_txns)
        for itx in all_inv_txns:
            acc = linked_accounts.get(f"plaid:{itx.get('account_id')}")
            if acc is None:
                inv_other_skipped += 1
                continue
            itype = str(itx.get("type") or "").lower()
            isub = str(itx.get("subtype") or "").lower()
            iname = str(itx.get("name") or "").lower()
            sec_info = inv_sec_by_id.get(str(itx.get("security_id") or "")) or {}
            ext_inv_tx_id = f"plaid_inv:{itx.get('investment_transaction_id')}"
            existing_itx = db.scalar(
                select(Transaction).where(
                    and_(Transaction.account_id == acc.id, Transaction.external_tx_id == ext_inv_tx_id)
                )
            )
            if (
                itype in ("buy", "sell")
                or isub in ("buy", "sell", "dividend reinvestment")
                or _is_equity_trade_text(iname)
            ):
                if existing_itx is not None:
                    existing_itx.status = "removed"
                    existing_itx.is_excluded_from_cashflow = True
                inv_trades_skipped += 1
                continue

            is_rsu_or_vest = _is_rsu_vest_text(iname) or isub == "stock distribution"
            is_inflow = (
                itype == "transfer"
                or isub in ("stock distribution", "transfer", "deposit", "contribution")
                or (itype == "cash" and isub in ("contribution", "deposit", "transfer"))
                or any(
                    w in iname
                    for w in (
                        "contribution",
                        "deposit",
                        "vest",
                        "transfer in",
                        "stock plan",
                        "rsu",
                        "gsu",
                        "lapse",
                        "equity award",
                        "restricted stock",
                        "journal",
                        "share deposit",
                    )
                )
            )
            raw_amt = Decimal(str(itx.get("amount") or "0"))
            inflow_minor = abs(_to_minor(raw_amt))
            if inflow_minor <= 0:
                qty = abs(Decimal(str(itx.get("quantity") or "0")))
                px = abs(Decimal(str(itx.get("price") or "0")))
                if px <= 0:
                    px = abs(Decimal(str(sec_info.get("close_price") or "0")))
                if qty > 0 and px > 0:
                    inflow_minor = _to_minor(qty * px)
            if not is_inflow or inflow_minor <= 0:
                inv_other_skipped += 1
                continue
            cat_name = "RSU / Equity Vesting" if is_rsu_or_vest else "Investment Contribution"
            cat = _resolve_category(db, ctx.household_id, cat_name, True, cat_cache)
            if existing_itx is not None:
                if existing_itx.amount_minor <= 0:
                    existing_itx.amount_minor = inflow_minor
                if is_rsu_or_vest:
                    existing_itx.category_id = cat.id
                inv_txns_saved += 1
            else:
                desc = str(itx.get("name") or "Investment Contribution")[:160]
                posted_dt = date.fromisoformat(str(itx.get("date") or today_dt.isoformat()))
                db.add(
                    Transaction(
                        household_id=ctx.household_id,
                        account_id=acc.id,
                        external_tx_id=ext_inv_tx_id,
                        idempotency_fingerprint=ext_inv_tx_id,
                        posted_date=posted_dt,
                        amount_minor=inflow_minor,
                        currency=acc.currency or "USD",
                        status="posted",
                        merchant_raw=desc,
                        merchant_normalized=desc,
                        description_raw=desc,
                        category_id=cat.id,
                        is_internal_transfer=True,
                    )
                )
                inv_txns_saved += 1

        div_by_acc: dict[str, int] = {}
        for itx in all_inv_txns:
            acc = linked_accounts.get(f"plaid:{itx.get('account_id')}")
            if acc is None:
                continue
            itype = str(itx.get("type") or "").lower()
            isub = str(itx.get("subtype") or "").lower()
            iname = str(itx.get("name") or "").lower()
            tx_dt_str = str(itx.get("date") or today_dt.isoformat())
            if not tx_dt_str.startswith(str(today_dt.year)):
                continue
            if isub == "dividend" or (itype == "cash" and "dividend" in f"{isub} {iname}"):
                div_amt = abs(_to_minor(itx.get("amount") or "0"))
                if div_amt > 0:
                    div_by_acc[acc.id] = div_by_acc.get(acc.id, 0) + div_amt
        if div_by_acc:
            p_start = date(today_dt.year, today_dt.month, 1)
            p_end = (
                date(today_dt.year + 1, 1, 1) - timedelta(days=1)
                if today_dt.month == 12
                else date(today_dt.year, today_dt.month + 1, 1) - timedelta(days=1)
            )
            for acc_id, div_minor in div_by_acc.items():
                acc_obj = next(a for a in linked_accounts.values() if a.id == acc_id)
                st = db.scalar(
                    select(PortfolioStatement).where(
                        and_(
                            PortfolioStatement.account_id == acc_id,
                            PortfolioStatement.period_start == p_start,
                            PortfolioStatement.period_end == p_end,
                        )
                    )
                )
                if st is None:
                    if acc_obj.current_balance_minor > 0:
                        db.add(
                            PortfolioStatement(
                                household_id=ctx.household_id,
                                account_id=acc_id,
                                period_start=p_start,
                                period_end=p_end,
                                beginning_value_minor=acc_obj.current_balance_minor,
                                ending_value_minor=acc_obj.current_balance_minor,
                                net_contributions_minor=0,
                                dividends_minor=div_minor,
                                organic_growth_minor=0,
                                growth_bps=0,
                                source_type="plaid",
                            )
                        )
                else:
                    st.dividends_minor = div_minor
    except PlaidItemLoginRequired:
        if accounts_updated == 0:
            raise
        partial_mfa_notice = True
    except ApiError as exc:
        inv_txns_err = (exc.message or exc.code or "API_ERROR")[:80]
        if "ADDITIONAL_CONSENT_REQUIRED" in inv_txns_err.upper() or "CONSENT" in inv_txns_err.upper():
            investments_consent_needed = True

    return {
        "inv_txns_raw": inv_txns_raw,
        "inv_txns_saved": inv_txns_saved,
        "inv_trades_skipped": inv_trades_skipped,
        "inv_other_skipped": inv_other_skipped,
        "inv_txns_err": inv_txns_err,
        "investments_consent_needed": investments_consent_needed,
        "partial_mfa_notice": partial_mfa_notice,
    }


def _pct_to_bps(pct_val: Any) -> int | None:
    if pct_val is None:
        return None
    try:
        return int((Decimal(str(pct_val)) * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    except Exception:
        return None


def sync_plaid_liabilities(
    *,
    db: Session,
    ctx: ViewerContext,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    linked_accounts: dict[str, Account],
    accounts_updated: int,
    now_iso: str,
) -> tuple[int, bool]:
    """Best-effort /liabilities/get sync returning (liabilities_updated, partial_mfa_notice)."""
    liabilities_updated = 0
    partial_mfa_notice = False
    try:
        liab_res = transport.post_json(
            creds["env"],
            "/liabilities/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
        )
        liab_data = liab_res.get("liabilities") or {}

        def _upsert_liab(acc_id: str, ltype: str, fields: dict[str, Any]) -> None:
            nonlocal liabilities_updated
            row = db.scalar(select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id == acc_id))
            if row is None:
                row = AccountLiabilityDetail(household_id=ctx.household_id, account_id=acc_id, liability_type=ltype)
                db.add(row)
            else:
                row.liability_type = ltype
            for k, v in fields.items():
                setattr(row, k, v)
            row.updated_at = now_iso
            liabilities_updated += 1

        for cr in liab_data.get("credit") or []:
            acc = linked_accounts.get(f"plaid:{cr.get('account_id')}")
            if acc is None:
                continue
            aprs = cr.get("aprs") or []
            purchase_apr = next(
                (a.get("apr_percentage") for a in aprs if str(a.get("apr_type") or "").lower() == "purchase_apr"),
                aprs[0].get("apr_percentage") if aprs else None,
            )
            _upsert_liab(
                acc.id,
                "credit",
                {
                    "apr_bps": _pct_to_bps(purchase_apr),
                    "minimum_payment_minor": _to_minor(cr.get("minimum_payment_amount")) if cr.get("minimum_payment_amount") is not None else None,
                    "last_statement_balance_minor": _to_minor(cr.get("last_statement_balance")) if cr.get("last_statement_balance") is not None else None,
                    "next_payment_due_date": str(cr.get("next_payment_due_date"))[:10] if cr.get("next_payment_due_date") else None,
                    "last_payment_amount_minor": _to_minor(cr.get("last_payment_amount")) if cr.get("last_payment_amount") is not None else None,
                    "is_overdue": bool(cr.get("is_overdue", False)),
                },
            )

        for mg in liab_data.get("mortgage") or []:
            acc = linked_accounts.get(f"plaid:{mg.get('account_id')}")
            if acc is None:
                continue
            ir = mg.get("interest_rate") or {}
            _upsert_liab(
                acc.id,
                "mortgage",
                {
                    "apr_bps": _pct_to_bps(ir.get("percentage")),
                    "minimum_payment_minor": _to_minor(mg.get("next_monthly_payment")) if mg.get("next_monthly_payment") is not None else None,
                    "next_payment_due_date": str(mg.get("next_payment_due_date"))[:10] if mg.get("next_payment_due_date") else None,
                    "last_payment_amount_minor": _to_minor(mg.get("last_payment_amount")) if mg.get("last_payment_amount") is not None else None,
                    "origination_principal_minor": _to_minor(mg.get("origination_principal_amount")) if mg.get("origination_principal_amount") is not None else None,
                    "ytd_interest_paid_minor": _to_minor(mg.get("ytd_interest_paid")) if mg.get("ytd_interest_paid") is not None else None,
                    "ytd_principal_paid_minor": _to_minor(mg.get("ytd_principal_paid")) if mg.get("ytd_principal_paid") is not None else None,
                    "maturity_date": str(mg.get("maturity_date"))[:10] if mg.get("maturity_date") else None,
                    "is_overdue": bool(mg.get("is_past_due", False)),
                },
            )

        for st_loan in liab_data.get("student") or []:
            acc = linked_accounts.get(f"plaid:{st_loan.get('account_id')}")
            if acc is None:
                continue
            _upsert_liab(
                acc.id,
                "student",
                {
                    "apr_bps": _pct_to_bps(st_loan.get("interest_rate_percentage")),
                    "minimum_payment_minor": _to_minor(st_loan.get("minimum_payment_amount")) if st_loan.get("minimum_payment_amount") is not None else None,
                    "next_payment_due_date": str(st_loan.get("next_payment_due_date"))[:10] if st_loan.get("next_payment_due_date") else None,
                    "last_payment_amount_minor": _to_minor(st_loan.get("last_payment_amount")) if st_loan.get("last_payment_amount") is not None else None,
                    "origination_principal_minor": _to_minor(st_loan.get("origination_principal_amount")) if st_loan.get("origination_principal_amount") is not None else None,
                    "ytd_interest_paid_minor": _to_minor(st_loan.get("ytd_interest_paid")) if st_loan.get("ytd_interest_paid") is not None else None,
                    "ytd_principal_paid_minor": _to_minor(st_loan.get("ytd_principal_paid")) if st_loan.get("ytd_principal_paid") is not None else None,
                    "is_overdue": bool(st_loan.get("is_overdue", False)),
                },
            )
    except PlaidItemLoginRequired:
        if accounts_updated == 0:
            raise
        partial_mfa_notice = True
    except ApiError:
        pass
    return liabilities_updated, partial_mfa_notice


def sync_plaid_recurring_streams(
    *,
    db: Session,
    ctx: ViewerContext,
    transport: PlaidTransport,
    creds: dict[str, Any],
    access_token: str,
    linked_accounts: dict[str, Account],
    accounts_updated: int,
    now_iso: str,
) -> tuple[int, bool]:
    """Best-effort /transactions/recurring/get sync returning (recurring_streams_synced, partial_mfa_notice)."""
    recurring_streams_synced = 0
    partial_mfa_notice = False
    try:
        rec_res = transport.post_json(
            creds["env"],
            "/transactions/recurring/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
        )
        for direction_key, direction_val in (("inflow_streams", "inflow"), ("outflow_streams", "outflow")):
            for st in rec_res.get(direction_key) or []:
                acc = linked_accounts.get(f"plaid:{st.get('account_id')}")
                stream_id = str(st.get("stream_id") or "").strip()
                if acc is None or not stream_id:
                    continue
                avg_amt = st.get("average_amount") or {}
                last_amt = st.get("last_amount") or {}
                pfc = st.get("personal_finance_category") or {}
                cat_lbl = str(pfc.get("primary") or (st.get("category") or ["Uncategorized"])[0]).replace("_", " ").title()[:80]
                avg_minor = abs(_to_minor(avg_amt.get("amount") if isinstance(avg_amt, dict) else avg_amt))
                last_minor = abs(_to_minor(last_amt.get("amount") if isinstance(last_amt, dict) else last_amt))

                existing_rec = db.scalar(
                    select(PlaidRecurringStream).where(
                        and_(
                            PlaidRecurringStream.household_id == ctx.household_id,
                            PlaidRecurringStream.plaid_stream_id == stream_id,
                        )
                    )
                )
                if existing_rec is None:
                    existing_rec = PlaidRecurringStream(
                        household_id=ctx.household_id,
                        account_id=acc.id,
                        plaid_stream_id=stream_id,
                        direction=direction_val,
                    )
                    db.add(existing_rec)
                existing_rec.account_id = acc.id
                existing_rec.direction = direction_val
                existing_rec.merchant_name = str(st.get("merchant_name") or st.get("description") or "Recurring")[:160]
                existing_rec.description = str(st.get("description") or "")[:240]
                existing_rec.category_name = cat_lbl
                existing_rec.frequency = str(st.get("frequency") or "MONTHLY").upper()[:32]
                existing_rec.average_amount_minor = avg_minor
                existing_rec.last_amount_minor = last_minor
                existing_rec.predicted_next_date = str(st.get("predicted_next_date"))[:10] if st.get("predicted_next_date") else None
                existing_rec.is_active = bool(st.get("is_active", True))
                existing_rec.status = str(st.get("status") or "MATURE")[:32]
                existing_rec.updated_at = now_iso
                recurring_streams_synced += 1
    except PlaidItemLoginRequired:
        if accounts_updated == 0:
            raise
        partial_mfa_notice = True
    except ApiError:
        pass
    return recurring_streams_synced, partial_mfa_notice
