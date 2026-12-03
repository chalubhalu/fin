"""Recurring streams & investment flow matching (V36-BE-03, split from cashflow_service.py)."""
from __future__ import annotations

import json
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AuditLog,
    CashflowModelRecord,
    PaystubSnapshot,
    PlaidRecurringStream,
    PortfolioStatement,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import ScopeType, ViewerContext, get_account_split_bps, scoped_accounts_stmt
from app.services.portfolio_math import _classify_portfolio_account_type, _is_equity_trade_text, _is_rsu_vest_text, attribute_minor



def infer_monthly_investment_flows(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    months: int = 6,
) -> list[dict[str, Any]]:
    """Infer per-account monthly investment inflows from Plaid/statements, transfers, and latest paystubs."""
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    inv_accounts = [
        a
        for a in accounts
        if a.account_class in ("investment", "retirement")
        or _classify_portfolio_account_type(a) in ("hsa", "education", "taxable_brokerage", "retirement")
    ]
    if not inv_accounts:
        return []

    def _match_inv_account(
        keywords: tuple[str, ...],
        classes: tuple[str, ...] = ("investment", "retirement"),
        fallback_first: bool = False,
    ) -> Account | None:
        pool = [a for a in inv_accounts if a.account_class in classes]
        for a in pool:
            hay = " ".join(
                p for p in (a.institution_id or "", a.custom_institution_name or "", a.name, a.account_subtype) if p
            ).lower()
            if any(kw in hay for kw in keywords):
                return a
        return pool[0] if fallback_first and pool else None

    window_months = max(1, months)
    cutoff_dt = date.today() - timedelta(days=30 * window_months)
    flows_by_acc: dict[str, dict[str, Any]] = {}

    def _add_flow(acc: Account, monthly_minor: int, source: str, basis: str) -> None:
        if monthly_minor <= 0:
            return
        cur = flows_by_acc.get(acc.id)
        if cur is None:
            flows_by_acc[acc.id] = {
                "target_account_id": acc.id,
                "account_name": acc.name,
                "institution_id": acc.institution_id,
                "monthly_amount_minor": monthly_minor,
                "source": source,
                "basis_label": basis,
            }
        else:
            cur["monthly_amount_minor"] += monthly_minor
            if basis not in cur["basis_label"]:
                cur["basis_label"] = f"{cur['basis_label']} + {basis}"

    # 1a. PortfolioStatement net contributions
    inv_ids = [a.id for a in inv_accounts]
    stmts = list(
        db.scalars(
            select(PortfolioStatement).where(
                and_(
                    PortfolioStatement.account_id.in_(inv_ids),
                    PortfolioStatement.period_end >= cutoff_dt,
                    PortfolioStatement.net_contributions_minor > 0,
                )
            )
        )
    )
    stmt_sum: dict[str, int] = defaultdict(int)
    stmt_months: dict[str, set[str]] = defaultdict(set)
    for st in stmts:
        split_bps = get_account_split_bps(db, next(a for a in inv_accounts if a.id == st.account_id), ctx.user_id, scope)
        stmt_sum[st.account_id] += attribute_minor(st.net_contributions_minor, split_bps)
        stmt_months[st.account_id].add(st.period_end.strftime("%Y-%m"))
    for acc_id, tot in stmt_sum.items():
        acc = next(a for a in inv_accounts if a.id == acc_id)
        denom = max(1, len(stmt_months[acc_id]))
        _add_flow(acc, tot // denom, "post_tax_surplus", "Statements")

    # 1b. Plaid /investments/transactions/get contributions
    plaid_inv_txs = list(
        db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.account_id.in_(inv_ids),
                    Transaction.external_tx_id.like("plaid_inv:%"),
                    Transaction.amount_minor > 0,
                    Transaction.posted_date >= cutoff_dt,
                    Transaction.status.notin_(("removed", "split_parent")),
                )
            )
        )
    )
    plaid_sum: dict[str, int] = defaultdict(int)
    plaid_months: dict[str, set[str]] = defaultdict(set)
    for tx in plaid_inv_txs:
        acc = next(a for a in inv_accounts if a.id == tx.account_id)
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        plaid_sum[acc.id] += attribute_minor(tx.amount_minor, split_bps)
        plaid_months[acc.id].add(tx.posted_date.strftime("%Y-%m"))
    for acc_id, tot in plaid_sum.items():
        acc = next(a for a in inv_accounts if a.id == acc_id)
        denom = max(1, len(plaid_months[acc_id]))
        _add_flow(acc, tot // denom, "post_tax_surplus", "Plaid Investment Sync")

    # 2. Bank-to-investment transfers in Transaction rows
    non_inv_ids = [a.id for a in accounts if a.account_class not in ("investment", "retirement")]
    if non_inv_ids:
        xfer_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(non_inv_ids),
                        Transaction.amount_minor < 0,
                        Transaction.posted_date >= cutoff_dt,
                        Transaction.status.notin_(("removed", "split_parent")),
                    )
                )
            )
        )
        xfer_sum: dict[str, int] = defaultdict(int)
        xfer_months: dict[str, set[str]] = defaultdict(set)
        dep_accounts = [a for a in accounts if a.id in set(non_inv_ids)]
        for tx in xfer_txs:
            matched_acc = match_investment_account_from_tx(tx, inv_accounts, dep_accounts)
            if matched_acc is not None and matched_acc.id not in plaid_sum:
                src_acc = next(a for a in accounts if a.id == tx.account_id)
                split_bps = get_account_split_bps(db, src_acc, ctx.user_id, scope)
                xfer_sum[matched_acc.id] += abs(attribute_minor(tx.amount_minor, split_bps))
                xfer_months[matched_acc.id].add(tx.posted_date.strftime("%Y-%m"))
        for acc_id, tot in xfer_sum.items():
            acc = next(a for a in inv_accounts if a.id == acc_id)
            denom = max(1, len(xfer_months[acc_id]))
            _add_flow(acc, tot // denom, "post_tax_surplus", "Bank Transfers")

    # 3. Latest PaystubSnapshot equity & retirement streams
    stub_conds = [PaystubSnapshot.household_id == ctx.household_id]
    if scope == "mine":
        stub_conds.append(PaystubSnapshot.partner_user_id == ctx.user_id)
    elif scope == "partner":
        stub_conds.append(PaystubSnapshot.partner_user_id != ctx.user_id)

    stubs = list(
        db.scalars(select(PaystubSnapshot).where(and_(*stub_conds)).order_by(PaystubSnapshot.pay_date.desc()))
    )
    latest_by_partner: dict[str, PaystubSnapshot] = {}
    for st in stubs:
        latest_by_partner.setdefault(st.partner_user_id, st)

    for st in latest_by_partner.values():
        if st.is_full_year_summary or st.periods_elapsed >= st.pay_periods_per_year:
            ann_factor = Decimal(1)
        else:
            ann_factor = Decimal(max(1, st.pay_periods_per_year)) / Decimal(max(1, st.periods_elapsed))

        def _ann_monthly(ytd_val: int) -> int:
            if ytd_val <= 0:
                return 0
            return int((Decimal(ytd_val) * ann_factor / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

        rsu_ytd = st.ytd_rsu_offset_minor if st.ytd_rsu_offset_minor > 0 else st.ytd_rsu_minor
        rsu_m = _ann_monthly(rsu_ytd)
        if rsu_m > 0:
            rsu_acc = _match_inv_account(("schwab", "etrade", "morgan_stanley", "robinhood", "fidelity"), ("investment",), fallback_first=True)
            if rsu_acc is not None:
                _add_flow(rsu_acc, rsu_m, "payroll_rsu", "Paystub RSU")

        k401_ytd = st.ytd_pretax_401k_minor + st.ytd_aftertax_401k_minor + st.ytd_employer_401k_match_minor
        k401_m = _ann_monthly(k401_ytd)
        if k401_m > 0:
            k401_acc = _match_inv_account(("401k", "vanguard", "fidelity", "schwab"), ("retirement",), fallback_first=True)
            if k401_acc is not None:
                _add_flow(k401_acc, k401_m, "payroll_pretax", "Paystub 401(k)")

        hsa_m = _ann_monthly(st.ytd_pretax_hsa_minor + st.ytd_hsa_er_seed_minor)
        if hsa_m > 0:
            hsa_acc = _match_inv_account(("healthequity", "hsa"))
            if hsa_acc is not None:
                _add_flow(hsa_acc, hsa_m, "payroll_pretax", "Paystub HSA")

        fsa_m = _ann_monthly(st.ytd_pretax_health_fsa_minor)
        if fsa_m > 0:
            fsa_acc = _match_inv_account(("fsa", "limited purpose", "healthequity"))
            if fsa_acc is not None:
                _add_flow(fsa_acc, fsa_m, "payroll_pretax", "Paystub FSA")

        p529_m = _ann_monthly(st.ytd_529_minor)
        if p529_m > 0:
            acc_529 = _match_inv_account(("my529", "529"))
            if acc_529 is not None:
                _add_flow(acc_529, p529_m, "post_tax_surplus", "Paystub 529")

    out = list(flows_by_acc.values())
    out.sort(key=lambda x: x["monthly_amount_minor"], reverse=True)
    return out



def _recurring_monthly_minor(avg_minor: int, frequency: str) -> int:
    freq = (frequency or "MONTHLY").upper()
    amt = Decimal(avg_minor)
    if freq == "WEEKLY":
        return int((amt * Decimal(52) / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    if freq == "BIWEEKLY":
        return int((amt * Decimal(26) / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    if freq == "SEMI_MONTHLY":
        return int((amt * Decimal(2)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    if freq == "ANNUALLY":
        return int((amt / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    return int(amt)


def get_recurring_streams(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
) -> dict[str, Any]:
    """Return Plaid ML-detected recurring inflow/outflow streams for visible scoped accounts."""
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    if not acc_ids:
        return {
            "scope": scope,
            "inflows": [],
            "outflows": [],
            "monthly_recurring_outflow_minor": 0,
            "monthly_recurring_inflow_minor": 0,
        }

    rows = list(
        db.scalars(
            select(PlaidRecurringStream)
            .where(
                and_(
                    PlaidRecurringStream.household_id == ctx.household_id,
                    PlaidRecurringStream.account_id.in_(acc_ids),
                    PlaidRecurringStream.is_active.is_(True),
                )
            )
            .order_by(PlaidRecurringStream.average_amount_minor.desc())
        )
    )
    inflows: list[dict[str, Any]] = []
    outflows: list[dict[str, Any]] = []
    investment_outflows: list[dict[str, Any]] = []
    monthly_in = 0
    monthly_out = 0
    inv_accounts = [
        a
        for a in accounts
        if not a.is_liability
        and (
            a.account_class in ("investment", "retirement")
            or _classify_portfolio_account_type(a) in ("hsa", "education", "taxable_brokerage", "retirement")
        )
    ]
    inv_ids = {a.id for a in inv_accounts}
    dep_accounts = [a for a in accounts if a.id not in inv_ids and not a.is_liability]

    for r in rows:
        acc = acc_map[r.account_id]
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)
        avg_m = attribute_minor(r.average_amount_minor, split_bps)
        last_m = attribute_minor(r.last_amount_minor, split_bps)
        monthly_eq = _recurring_monthly_minor(avg_m, r.frequency)
        dto = {
            "id": r.id,
            "account_id": r.account_id,
            "account_name": acc.name,
            "plaid_stream_id": r.plaid_stream_id,
            "direction": r.direction,
            "merchant_name": r.merchant_name,
            "description": r.description,
            "category_name": r.category_name,
            "frequency": r.frequency,
            "average_amount_minor": avg_m,
            "last_amount_minor": last_m,
            "monthly_equivalent_minor": monthly_eq,
            "predicted_next_date": r.predicted_next_date,
            "is_active": bool(r.is_active),
            "status": r.status,
        }
        if r.direction == "inflow":
            inflows.append(dto)
            monthly_in += monthly_eq
        else:
            from types import SimpleNamespace

            pseudo_tx = SimpleNamespace(
                account_id=r.account_id,
                merchant_normalized=r.merchant_name,
                description_raw=r.description,
                merchant_raw=r.merchant_name,
            )
            desc_low = f"{r.merchant_name or ''} {r.description or ''}".lower()
            is_tuition_kw = any(t in desc_low for t in ("tuition", "preschool", "daycare", "school", "childcare"))
            is_529_desc = (not is_tuition_kw) and (
                any(k in desc_low for k in ("my529", "uesp", "utah ed", "utah educ", "utah educational"))
                or bool(re.search(r"\b529\b", desc_low))
            )
            matched_inv = match_investment_account_from_tx(
                pseudo_tx,  # type: ignore[arg-type]
                inv_accounts,
                dep_accounts,
                cat_name=r.category_name,
            )
            if matched_inv is not None or is_529_desc:
                investment_outflows.append(dto)
            else:
                outflows.append(dto)
                monthly_out += monthly_eq

    return {
        "scope": scope,
        "inflows": inflows,
        "outflows": outflows,
        "investment_outflows": investment_outflows,
        "monthly_recurring_outflow_minor": monthly_out,
        "monthly_recurring_inflow_minor": monthly_in,
    }


_INVESTMENT_INST_ALIASES: dict[str, tuple[str, ...]] = {
    "robinhood_brokerage": ("robinhood securities", "robinhood markets", "robinhood brokerage", "robinhood"),
    "schwab": ("charles schwab", "schwab"),
    "vanguard": ("vanguard",),
    "fidelity": ("fidelity", "fid bkg"),
    "my529": ("utah ed", "utah educ", "utah educational", "utah 529", "uesp", "my529", "529"),
    "healthequity": ("healthequity", "health equity", "hsa"),
    "etrade": ("etrade", "e*trade", "e-trade"),
    "morgan_stanley": ("morgan stanley",),
    "wealthfront": ("wealthfront",),
    "betterment": ("betterment",),
    "coinbase": ("coinbase",),
}

_GENERIC_ACCT_TOKENS = {
    "custom",
    "plaid",
    "account",
    "accounts",
    "investment",
    "investments",
    "retirement",
    "brokerage",
    "savings",
    "checking",
    "manual",
    "fund",
    "trust",
    "individual",
    "joint",
}


_NON_DISTINCTIVE_INV_TOKENS = _GENERIC_ACCT_TOKENS | {
    "529",
    "my529",
    "ira",
    "roth",
    "401k",
    "hsa",
    "eac",
    "equity",
    "award",
}


def _pick_best_inv_account(
    candidates: list[Account],
    desc_low: str,
    src_acc: Account | None,
) -> Account | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    def _score(ia: Account) -> tuple[int, str]:
        score = 0
        raw_tokens = [
            tok.strip(".,:;()[]{}")
            for tok in (ia.name or "").lower().split()
            if len(tok.strip(".,:;()[]{}")) >= 3
        ]
        if any(tok not in _NON_DISTINCTIVE_INV_TOKENS and tok in desc_low for tok in raw_tokens):
            score += 100
        if src_acc is not None and src_acc.owner_user_id and ia.owner_user_id == src_acc.owner_user_id:
            score += 50
        if src_acc is not None and (src_acc.visibility or "") != "joint" and (ia.visibility or "") != "joint":
            score += 10
        return (-score, (ia.name or "").lower())

    return sorted(candidates, key=_score)[0]


def match_investment_account_from_tx(
    tx: Transaction,
    inv_accounts: list[Account],
    dep_accounts: list[Account],
    cat_name: str | None = None,
) -> Account | None:
    """Match an outflow transaction to an investment/retirement/529/HSA account without misclassifying depository transfers."""
    if not inv_accounts:
        return None

    desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
    src_acc = next((da for da in dep_accounts if da.id == tx.account_id), None)

    if not desc_low.strip():
        return None

    # Guard: Robinhood checking/savings/gold/cash/debit must NEVER match a brokerage account.
    if "robinhood" in desc_low and any(
        w in desc_low for w in ("checking", "savings", "gold", "cash", "debit")
    ):
        return None

    # Guard: if description explicitly names a depository account that exists, do not misclassify as investment.
    if dep_accounts:
        for da in dep_accounts:
            if da.id == tx.account_id:
                continue
            da_name = (da.name or "").strip().lower()
            if len(da_name) >= 4 and da_name in desc_low:
                return None
        for phrase in ("robinhood savings", "robinhood gold", "robinhood cash", "sfcu savings"):
            if phrase in desc_low:
                brand = phrase.split()[0]
                if any(
                    brand in (da.name or "").lower() or brand in (da.institution_id or "").lower()
                    for da in dep_accounts
                ):
                    return None
        if "checking" in desc_low and any(
            da.id != tx.account_id
            and ((da.account_subtype or "").lower() == "checking" or "checking" in (da.name or "").lower())
            for da in dep_accounts
        ):
            return None

    # Subtype-aware matching first so Roth IRA / Traditional IRA / 401k / 529 / HSA / Schwab EAC
    # resolve to the exact matching account before falling back to generic institution aliases.
    subtype_rules: list[tuple[tuple[str, ...], Any]] = [
        (("roth ira", "roth"), lambda ia, txt: "roth" in txt or (ia.account_subtype or "").lower() == "roth"),
        (
            ("traditional ira", "ira"),
            lambda ia, txt: ("ira" in txt and "roth" not in txt) or (ia.account_subtype or "").lower() in ("ira", "traditional_ira"),
        ),
        (("401k", "401(k)"), lambda ia, txt: "401k" in txt or "401(k)" in txt or (ia.account_subtype or "").lower() == "401k"),
        (
            (
                "my529",
                "uesp",
                "utah ed",
                "utah educ",
                "utah educational",
                "utah 529",
                "529 plan",
                "529 contrib",
                "529 college",
                "529 savings",
            ),
            lambda ia, txt: "529" in txt or "uesp" in txt or "utah ed" in txt or (ia.account_subtype or "").lower() == "529",
        ),
        (
            ("healthequity", "health equity", "hsa"),
            lambda ia, txt: "hsa" in txt or "healthequity" in txt or (ia.account_subtype or "").lower() == "hsa",
        ),
        (
            ("schwab eac", "equity award"),
            lambda ia, txt: "schwab" in txt or "equity" in txt,
        ),
    ]
    is_tuition = any(t in desc_low for t in ("tuition", "preschool", "daycare", "school", "childcare"))
    if not is_tuition and re.search(r"\b529\b", desc_low):
        matches_529 = [
            ia
            for ia in inv_accounts
            if "529" in f"{(ia.institution_id or '').lower()} {(ia.custom_institution_name or '').lower()} {(ia.name or '').lower()}"
            or "uesp" in f"{(ia.institution_id or '').lower()} {(ia.custom_institution_name or '').lower()} {(ia.name or '').lower()}"
            or (ia.account_subtype or "").lower() == "529"
        ]
        if matches_529:
            return _pick_best_inv_account(matches_529, desc_low, src_acc)

    for desc_kws, ia_pred in subtype_rules:
        if any(kw in desc_low for kw in desc_kws):
            matches = [
                ia
                for ia in inv_accounts
                if ia_pred(ia, f"{(ia.institution_id or '').lower()} {(ia.custom_institution_name or '').lower()} {(ia.name or '').lower()}")
            ]
            if matches:
                return _pick_best_inv_account(matches, desc_low, src_acc)

    alias_matches: list[Account] = []
    for ia in inv_accounts:
        inst_key = (ia.institution_id or "").strip().lower().replace("-", "_")
        ia_text = f"{inst_key} {(ia.custom_institution_name or '').lower()} {(ia.name or '').lower()}"
        matched = False
        if inst_key in _INVESTMENT_INST_ALIASES and any(alias in desc_low for alias in _INVESTMENT_INST_ALIASES[inst_key]):
            matched = True
        else:
            for alias_key, aliases in _INVESTMENT_INST_ALIASES.items():
                key_words = alias_key.replace("_", " ")
                if (key_words in ia_text or alias_key in ia_text) and any(alias in desc_low for alias in aliases):
                    matched = True
                    break
        if matched:
            alias_matches.append(ia)
    if alias_matches:
        return _pick_best_inv_account(alias_matches, desc_low, src_acc)

    token_matches: list[Account] = []
    for ia in inv_accounts:
        inst_key = (ia.institution_id or "").strip().lower().replace("-", "_")
        raw_parts = f"{ia.name or ''} {ia.custom_institution_name or ''} {inst_key.replace('_', ' ')}".lower()
        tokens = [
            tok.strip(".,:;()[]{}")
            for tok in raw_parts.split()
            if len(tok.strip(".,:;()[]{}")) >= 4 and tok.strip(".,:;()[]{}") not in _GENERIC_ACCT_TOKENS
        ]
        if any(tok in desc_low for tok in tokens):
            token_matches.append(ia)
    if token_matches:
        return _pick_best_inv_account(token_matches, desc_low, src_acc)

    if "brokerage" in desc_low:
        brk_matches = [
            ia
            for ia in inv_accounts
            if _classify_portfolio_account_type(ia) == "taxable_brokerage" or "brokerage" in (ia.name or "").lower()
        ]
        if brk_matches:
            return _pick_best_inv_account(brk_matches, desc_low, src_acc)

    return None


