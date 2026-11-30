"""Automagic Document -> Tax / Cashflow / Portfolio / Transactions Auto-Feed Pipeline (v1.2.0)."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    CashflowModelRecord,
    Category,
    Holding,
    PaystubSnapshot,
    PortfolioStatement,
    Security,
    TaxProfile,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import ViewerContext
from app.services.import_service import _parse_csv_bytes, compute_idempotency_fingerprint
from app.services.pdf_parser import _money_to_minor, _parse_flexible_date, extract_pdf_layout_and_tables, extract_statement_fields, parse_paystub_pdf
from app.services.portfolio_math import _is_equity_trade_text, _is_rsu_vest_text
from app.services.statement_scanner import (
    _HOLDING_LINE_RE,
    _can_update_live_balance_from_doc,
    _parse_short_date,
    detect_institution,
    detect_statement_kind,
    get_plaid_tx_coverage_start,
    is_balance_or_summary_row,
    is_plaid_linked_account,
    suggest_category,
)
from app.services.transfer_matcher import match_internal_transfers


def _last_money_on_line(line: str) -> int | None:
    matches = re.findall(r"\(?\$?\s*-?[\d,]+\.\d{2}\)?", line)
    if not matches:
        return None
    try:
        return abs(_money_to_minor(matches[-1]))
    except Exception:
        return None


def _extract_text_paystub_fields(text: str) -> dict[str, Any]:
    """Extract W-2, Google UKG tabular paystub text, or generic text paystub fields."""
    out: dict[str, Any] = {}
    low = text.lower()
    is_w2 = any(k in low for k in ("form w-2", "w-2", "wages, tips, other comp", "box 1", "box 2"))

    if is_w2:
        out["is_full_year_summary"] = True
        out["pay_periods_per_year"] = 24
        out["periods_elapsed"] = 24
        yr_m = re.search(r"\b(202[0-9])\b", text)
        if yr_m:
            out["tax_year"] = int(yr_m.group(1))
        w2_patterns = {
            "ytd_gross_minor": r"(?:box\s*1\b[^\n$]*|wages,?\s*tips,?\s*other\s*comp(?:ensation)?[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_fed_withheld_minor": r"(?:box\s*2\b[^\n$]*|federal\s*income\s*tax\s*withheld[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_ss_withheld_minor": r"(?:box\s*4\b[^\n$]*|social\s*security\s*tax\s*withheld[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_medicare_withheld_minor": r"(?:box\s*6\b[^\n$]*|medicare\s*tax\s*withheld[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_pretax_401k_minor": r"(?:box\s*12[^\n]*\bcode\s*d\b[^\n$]*|\bcode\s*d\b[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_pretax_hsa_minor": r"(?:box\s*12[^\n]*\bcode\s*w\b[^\n$]*|\bcode\s*w\b[:\s]+)\$?([\d,]+\.\d{2})",
            "ytd_ca_withheld_minor": r"(?:box\s*17\b[^\n$]*|state\s*income\s*tax[:\s]+)\$?([\d,]+\.\d{2})",
        }
        for field, pat in w2_patterns.items():
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                try:
                    out[field] = _money_to_minor(m.group(1))
                except Exception:
                    pass
        if out.get("ytd_gross_minor"):
            return out

    # Google UKG / tabular paystub line-by-line YTD extraction
    ukg_line_map: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("ytd_regular_minor", ("regular pay",)),
        ("ytd_bonus_minor", ("annual bonus", "bonus")),
        ("ytd_rsu_minor", ("goog stock unit", "gsu", "rsu", "stock unit")),
        ("ytd_gross_minor", ("gross pay", "ytd gross", "total gross")),
        ("ytd_pretax_401k_minor", ("401k pretax", "401(k) pretax", "401k pre-tax")),
        ("ytd_aftertax_401k_minor", ("401k after-tax", "401k aftertax")),
        ("ytd_employer_401k_match_minor", ("401k employer match", "401(k) employer match", "401(k) match", "company match", "employer match", "er 401k match", "employer contribution 401k")),
        ("ytd_pretax_hsa_minor", ("hsa employee", "hsa pretax")),
        ("ytd_hsa_er_seed_minor", ("hsa employer", "hsa seed", "hsa er")),
        ("ytd_fed_withheld_minor", ("federal income tax", "fed income tax", "federal tax withheld")),
        ("ytd_ca_withheld_minor", ("ca state income tax", "california state tax", "ca state tax")),
        ("ytd_medicare_withheld_minor", ("employee medicare", "medicare tax")),
        ("ytd_ss_withheld_minor", ("social security employee", "oasdi")),
        ("ytd_ca_vpdi_withheld_minor", ("ca voluntary plan", "ca vpdi", "ca sdi")),
    )
    for ln in text.splitlines():
        ln_low = ln.lower()
        for field, kws in ukg_line_map:
            if field not in out and any(kw in ln_low for kw in kws):
                val = _last_money_on_line(ln)
                if val is not None and val > 0:
                    out[field] = val
                    if field == "ytd_regular_minor":
                        matches = re.findall(r"\(?\$?\s*-?[\d,]+\.\d{2}\)?", ln)
                        if len(matches) >= 2:
                            try:
                                cur_val = abs(_money_to_minor(matches[-2]))
                                if 0 < cur_val <= val:
                                    out["periods_elapsed"] = max(1, min(24, round(val / cur_val)))
                            except Exception:
                                pass

    pay_dt_m = re.search(r"(?:pay\s*date|period\s*end)[:\s]+(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})", text, re.IGNORECASE)
    if pay_dt_m:
        parsed_dt = _parse_short_date(pay_dt_m.group(1), date.today().year)
        if parsed_dt:
            out["pay_date"] = parsed_dt
            if "periods_elapsed" not in out:
                dt_obj = date.fromisoformat(parsed_dt)
                out["periods_elapsed"] = max(1, min(24, round((dt_obj.timetuple().tm_yday / 365.0) * 24)))

    # Generic fallback regexes
    generic_patterns = {
        "ytd_gross_minor": r"(?:ytd\s*gross|gross\s*pay|total\s*gross)[:\s]+\$?([\d,]+\.\d{2})",
        "ytd_fed_withheld_minor": r"(?:fed(?:eral)?\s*(?:tax|withheld|withholding))[:\s]+\$?([\d,]+\.\d{2})",
        "ytd_ca_withheld_minor": r"(?:ca\s*(?:tax|withheld)|state\s*(?:tax|withheld))[:\s]+\$?([\d,]+\.\d{2})",
        "ytd_pretax_401k_minor": r"(?:401k|401\(k\))[:\s]+\$?([\d,]+\.\d{2})",
        "ytd_pretax_hsa_minor": r"(?:hsa)[:\s]+\$?([\d,]+\.\d{2})",
    }
    for field, pat in generic_patterns.items():
        if field not in out:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                try:
                    out[field] = _money_to_minor(m.group(1))
                except Exception:
                    pass
    return out


def _annualize_paystub_gross(parsed: dict[str, Any]) -> int:
    as_is = bool(parsed.get("is_full_year_summary")) or (
        int(parsed.get("periods_elapsed") or 1) >= int(parsed.get("pay_periods_per_year") or 24)
    )
    reg = int(parsed.get("ytd_regular_minor") or 0)
    bonus = int(parsed.get("ytd_bonus_minor") or 0)
    rsu = int(parsed.get("ytd_rsu_minor") or 0)
    hsa_er = int(parsed.get("ytd_hsa_er_seed_minor") or 0)
    imputed = int(parsed.get("ytd_imputed_minor") or 0)
    gross = int(parsed.get("ytd_gross_minor") or 0)
    ppy = max(1, int(parsed.get("pay_periods_per_year") or 24))
    elapsed = max(1, int(parsed.get("periods_elapsed") or 1))

    if reg > 0 or bonus > 0 or rsu > 0:
        ann_reg = reg if as_is else int((Decimal(reg) * Decimal(ppy) / Decimal(elapsed)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        return ann_reg + bonus + rsu + hsa_er + imputed
    if as_is:
        return gross
    return int((Decimal(gross) * Decimal(ppy) / Decimal(elapsed)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _upsert_cashflow_w2_income(
    db: Session,
    household_id: str,
    partner: User,
    annual_gross_minor: int,
    *,
    tax_year: int | None = None,
    pay_date_iso: str | None = None,
) -> None:
    if annual_gross_minor <= 0:
        return
    # Guard: do not let an older tax year overwrite a newer tax year's W-2 stream
    if tax_year is not None:
        newer_stub = db.scalar(
            select(PaystubSnapshot)
            .where(
                and_(
                    PaystubSnapshot.household_id == household_id,
                    PaystubSnapshot.partner_user_id == partner.id,
                    PaystubSnapshot.tax_year > tax_year,
                )
            )
            .limit(1)
        )
        if newer_stub is not None:
            return

    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == household_id))
    if record is None:
        record = CashflowModelRecord(
            household_id=household_id,
            income_streams_json="[]",
            fixed_expenses_json="[]",
            everyday_expenses_json='{"low_minor":0,"typical_minor":0,"high_minor":0,"categories":[]}',
            sporadic_buckets_json="[]",
        )
        db.add(record)
        db.flush()

    streams: list[dict[str, Any]] = json.loads(record.income_streams_json or "[]")
    matched_idx: int | None = None
    for idx, st in enumerate(streams):
        if st.get("owner_user_id") == partner.id and (
            st.get("auto_fed") or "w-2" in str(st.get("name", "")).lower() or "compensation" in str(st.get("name", "")).lower()
        ):
            matched_idx = idx
            break

    if matched_idx is not None:
        prev_yr = streams[matched_idx].get("tax_year")
        if prev_yr is not None and tax_year is not None and int(tax_year) < int(prev_yr):
            return

    entry = {
        "id": streams[matched_idx]["id"] if matched_idx is not None else new_uuid(),
        "name": f"{partner.display_name} W-2",
        "owner_user_id": partner.id,
        "cadence": "annual",
        "amount_minor": annual_gross_minor,
        "is_pretax": False,
        "auto_fed": True,
        "tax_year": tax_year,
        "pay_date": pay_date_iso,
    }
    if matched_idx is not None:
        streams[matched_idx] = entry
    else:
        streams.append(entry)
    record.income_streams_json = json.dumps(streams)


_SPENDING_CATEGORIES: tuple[str, ...] = (
    "Food & Drink",
    "Dining",
    "Groceries",
    "Shopping",
    "Travel",
    "Bills & Utilities",
    "Entertainment",
    "Health & Wellness",
    "Gas",
    "Automotive",
    "Home",
    "Personal",
    "Education",
    "Fees & Adjustments",
    "Gifts & Donations",
    "Professional Services",
    "Miscellaneous",
)


def _extract_spending_report(filename: str, extracted_text: str) -> dict[str, Any] | None:
    """Detect and parse Spending Report / Year-End Summary documents into monthly everyday expense buckets."""
    low = f"{filename}\n{extracted_text}".lower()
    has_report_kw = any(
        kw in low
        for kw in (
            "spending report",
            "spending summary",
            "year-end summary",
            "year end summary",
            "expense summary",
            "total spending",
            "total spent",
        )
    )

    categories: list[dict[str, Any]] = []
    seen_cats: set[str] = set()
    for ln in extracted_text.splitlines():
        ln_clean = ln.strip()
        if not ln_clean:
            continue
        for cat in _SPENDING_CATEGORIES:
            if cat.lower() in ln_clean.lower() and cat not in seen_cats:
                val = _last_money_on_line(ln_clean)
                if val is not None and val > 0:
                    seen_cats.add(cat)
                    categories.append({"name": cat, "amount_minor": val})
                break

    if not has_report_kw and len(categories) < 2:
        return None

    total_m = re.search(
        r"(?:total\s*spending|total\s*spent|total\s*expenses|grand\s*total)[:\s]+\$?([\d,]+\.\d{2})",
        extracted_text,
        re.IGNORECASE,
    )
    total_spending_minor = _money_to_minor(total_m.group(1)) if total_m else sum(c["amount_minor"] for c in categories)
    if total_spending_minor <= 0:
        return None

    months_covered = 1
    if any(k in low for k in ("annual", "year-end", "year end", "full year", "full-year")):
        months_covered = 12
    else:
        dates = re.findall(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b", extracted_text)
        parsed_dates: list[date] = []
        for d_raw in dates:
            iso = _parse_short_date(d_raw, date.today().year)
            if iso:
                try:
                    parsed_dates.append(date.fromisoformat(iso))
                except ValueError:
                    pass
        if len(parsed_dates) >= 2:
            span_months = max(1, round((max(parsed_dates) - min(parsed_dates)).days / 30.0))
            months_covered = 12 if span_months >= 10 else span_months

    monthly_spending_minor = total_spending_minor // max(1, months_covered)
    norm_cats = [
        {
            "name": c["name"],
            "low_minor": int(c["amount_minor"] // max(1, months_covered) * 0.85),
            "typical_minor": c["amount_minor"] // max(1, months_covered),
            "high_minor": int(c["amount_minor"] // max(1, months_covered) * 1.15),
        }
        for c in categories
    ]
    return {
        "total_spending_minor": total_spending_minor,
        "months_covered": months_covered,
        "monthly_spending_minor": monthly_spending_minor,
        "categories": norm_cats,
    }


def _upsert_cashflow_everyday_expenses(db: Session, household_id: str, sr: dict[str, Any]) -> None:
    monthly = int(sr.get("monthly_spending_minor") or 0)
    if monthly <= 0:
        return
    record = db.scalar(select(CashflowModelRecord).where(CashflowModelRecord.household_id == household_id))
    if record is None:
        record = CashflowModelRecord(
            household_id=household_id,
            income_streams_json="[]",
            fixed_expenses_json="[]",
            everyday_expenses_json="{}",
            sporadic_buckets_json="[]",
        )
        db.add(record)
        db.flush()

    ev = json.loads(record.everyday_expenses_json or "{}")
    if int(ev.get("typical_minor", 0)) == 0 or ev.get("auto_fed"):
        record.everyday_expenses_json = json.dumps(
            {
                "low_minor": int(monthly * 0.85),
                "typical_minor": monthly,
                "high_minor": int(monthly * 1.15),
                "categories": sr.get("categories", []),
                "auto_fed": True,
            }
        )


def _normalize_cc_amount(amt: int, desc: str, stmt_kind: str) -> int:
    if stmt_kind == "credit_card":
        low = desc.lower()
        is_payment_or_credit = any(k in low for k in ("payment", "credit", "refund", "autopay", "thank you"))
        if amt > 0 and not is_payment_or_credit:
            return -amt
        if amt < 0 and is_payment_or_credit:
            return -amt
    return amt


def _resolve_or_create_category(
    db: Session,
    household_id: str,
    cat_name: str,
    is_income: bool,
    cat_cache: dict[str, Category],
) -> Category:
    from app.services.category_normalizer import canonical_category_name

    canon = canonical_category_name(cat_name)
    key = canon.lower()
    if key in cat_cache:
        return cat_cache[key]
    cat = Category(
        household_id=household_id,
        name=canon[:80],
        group_type="income" if is_income else "expense",
    )
    db.add(cat)
    db.flush()
    cat_cache[key] = cat
    return cat


def _extract_csv_category_map(csv_text: str) -> dict[int, str]:
    """Extract optional Category column values indexed by parsed row order."""
    out: dict[int, str] = {}
    try:
        rows = list(csv.reader(io.StringIO(csv_text)))
        for idx, row in enumerate(rows):
            low_cells = [c.strip().lower() for c in row]
            if any(c in ("date", "posting date", "transaction date") for c in low_cells) and "category" in low_cells:
                cat_col = low_cells.index("category")
                for r_idx, data_row in enumerate(rows[idx + 1 :]):
                    if len(data_row) > cat_col and data_row[cat_col].strip():
                        out[r_idx] = data_row[cat_col].strip()
                break
    except Exception:
        pass
    return out


_INSTITUTION_LABELS: dict[str, str] = {
    "chase": "Chase",
    "amex": "Amex",
    "schwab": "Charles Schwab",
    "vanguard": "Vanguard",
    "stanford_fcu": "Stanford FCU",
    "citi": "Citi",
    "capital_one": "Capital One",
    "discover": "Discover",
    "bofa": "Bank of America",
    "wells_fargo": "Wells Fargo",
    "my529": "my529",
    "healthequity": "HealthEquity",
    "robinhood": "Robinhood",
    "fidelity": "Fidelity",
    "sofi": "SoFi",
    "ally": "Ally",
    "bilt": "Bilt",
    "apple_card": "Apple Card",
}


def _extract_mask_last4(haystack: str) -> str | None:
    """Extract a 4-digit account/card mask from filename or statement text, ignoring 4-digit years."""
    patterns = (
        r"-statements-(\d{4})-",
        r"(?:ending\s+in|card\s+ending\s+in|acct|account(?:\s+number|\s*#)?)\s*[:\-]?\s*(?:x+|\*+|\.\.\.)?\s*(\d{4})\b",
        r"(?:\.\.\.|\*|x{2,})(\d{4})\b",
        r"[_-](\d{4})(?:[_-]|\.(?:pdf|csv|txt|ofx|qfx))",
    )
    for pat in patterns:
        for m in re.finditer(pat, haystack, re.IGNORECASE):
            digits = m.group(1)
            if not (digits.startswith("19") or digits.startswith("20")):
                return digits
    return None


def infer_account_from_document(filename: str, extracted_text: str, category: str) -> dict[str, Any]:
    """Infer institution, mask_last4, account_class, account_type, and display name from a statement."""
    haystack = f"{filename}\n{extracted_text[:3000]}"
    mask = _extract_mask_last4(haystack)
    inst_id = detect_institution(haystack) or "custom"
    inst_label = _INSTITUTION_LABELS.get(inst_id)

    low = haystack.lower()
    if category == "portfolio_statements":
        acc_class = "investment"
        acc_type = "retirement" if any(k in low for k in ("401k", "401(k)", "ira", "roth")) else "brokerage"
        fallback_label = "Account"
    elif (
        detect_statement_kind(extracted_text) == "credit_card"
        or any(k in low for k in ("credit card", "minimum payment", "statements-"))
    ):
        acc_class = "credit"
        acc_type = "credit_card"
        fallback_label = "Card"
    else:
        acc_class = "depository"
        acc_type = "checking"
        fallback_label = "Account"

    base_label = inst_label or fallback_label
    if acc_class == "credit" and inst_label and "card" not in inst_label.lower():
        base_label = f"{inst_label} Card"
    elif acc_class != "credit" and inst_label:
        base_label = f"{inst_label} {acc_type.replace('_', ' ').title()}"

    name = f"{base_label} (...{mask})" if mask else base_label
    return {
        "name": name,
        "account_class": acc_class,
        "account_type": acc_type,
        "institution_id": inst_id,
        "mask_last4": mask,
    }


_CASH_SYMBOLS = {"CASH", "SPAXX", "VMFXX", "SWVXX", "FDRXX", "USD", "FCASH"}


def _infer_asset_class(symbol: str, name: str) -> str:
    sym = symbol.upper()
    low = name.lower()
    if sym in _CASH_SYMBOLS or "money market" in low or "cash" == low:
        return "cash"
    if any(k in low for k in ("bond", "treasury", "fixed income", "municipal")) or sym in ("BND", "AGG", "TLT", "VGIT"):
        return "fixed_income"
    if any(k in low for k in ("intl", "international", "emerging", "foreign", "ex-us")) or sym in ("VXUS", "IXUS", "VEA", "VWO"):
        return "intl_equity"
    return "us_equity"


def _synthesize_fund_symbol(fund_name: str) -> str:
    low = fund_name.lower()
    if "vanguard total stock" in low or "total stock market" in low:
        return "VTI"
    if "vanguard 500" in low or "institutional index" in low or "s&p 500" in low:
        return "VOO"
    if "vanguard total international" in low or "international stock" in low:
        return "VXUS"
    if "vanguard total bond" in low or "total bond market" in low:
        return "BND"
    if "fidelity 500" in low:
        return "FXAIX"
    if "money market" in low or "cash" in low or "fdic" in low:
        return "CASH"
    slug = re.sub(r"[^A-Z0-9]+", "", fund_name.upper())[:10]
    return slug or "FUND"


def _extract_csv_holdings(csv_text: str) -> list[dict[str, Any]]:
    """Parse Schwab/Vanguard/Fidelity/Robinhood/HealthEquity Positions CSVs into normalized holding dicts."""
    holdings: list[dict[str, Any]] = []
    try:
        rows = list(csv.reader(io.StringIO(csv_text)))
    except Exception:
        return holdings

    header_idx: int | None = None
    col_map: dict[str, int] = {}
    for idx, row in enumerate(rows[:15]):
        cells = [c.strip().lower() for c in row]
        sym_col = next((i for i, c in enumerate(cells) if c in ("symbol", "ticker", "ticker symbol")), None)
        name_col = next(
            (
                i
                for i, c in enumerate(cells)
                if c in ("fund", "fund name", "investment", "investment option", "description", "name", "security", "security name")
            ),
            None,
        )
        qty_col = next((i for i, c in enumerate(cells) if c in ("quantity", "qty", "shares", "units")), None)
        mv_col = next(
            (
                i
                for i, c in enumerate(cells)
                if c in ("market value", "current value", "value", "total value", "ending value", "balance", "ending balance")
            ),
            None,
        )
        if (sym_col is not None or name_col is not None) and (qty_col is not None or mv_col is not None):
            if mv_col is None and any(
                c in ("action", "event", "transaction type", "activity", "vest date", "transaction date")
                for c in cells
            ):
                return holdings
            header_idx = idx
            if sym_col is not None:
                col_map["symbol"] = sym_col
            if name_col is not None:
                col_map["name"] = name_col
            if qty_col is not None:
                col_map["qty"] = qty_col
            if mv_col is not None:
                col_map["mv"] = mv_col
            price_col = next(
                (i for i, c in enumerate(cells) if c in ("price", "last price", "unit price", "share price", "nav")),
                None,
            )
            if price_col is not None:
                col_map["price"] = price_col
            cb_col = next((i for i, c in enumerate(cells) if c in ("cost basis", "total cost", "basis", "cost")), None)
            if cb_col is not None:
                col_map["cb"] = cb_col
            break

    if header_idx is None:
        return holdings

    for row in rows[header_idx + 1 :]:
        raw_sym = row[col_map["symbol"]].strip().upper() if "symbol" in col_map and len(row) > col_map["symbol"] else ""
        raw_name = row[col_map["name"]].strip() if "name" in col_map and len(row) > col_map["name"] else ""
        if raw_sym in ("TOTAL", "ACCOUNT TOTAL", "CASH & CASH INVESTMENTS") or "TOTAL" in raw_sym:
            continue
        if raw_name.lower().startswith(("total", "subtotal", "account total", "grand total")) or raw_name.lower() == "total":
            continue

        if raw_sym:
            sym = re.sub(r"[^A-Z0-9.\-]", "", raw_sym)[:16]
        elif raw_name:
            sym = _synthesize_fund_symbol(raw_name)
        else:
            continue
        if not sym:
            continue

        sec_name = (raw_name or sym)[:160]
        qty_str = "0"
        if "qty" in col_map and len(row) > col_map["qty"]:
            q_raw = row[col_map["qty"]].replace(",", "").strip()
            if re.match(r"^-?\d+(?:\.\d+)?$", q_raw):
                qty_str = q_raw

        mv_minor = 0
        if "mv" in col_map and len(row) > col_map["mv"]:
            try:
                mv_minor = _money_to_minor(row[col_map["mv"]])
            except Exception:
                mv_minor = 0

        price_str = "0"
        if "price" in col_map and len(row) > col_map["price"]:
            p_raw = row[col_map["price"]].replace("$", "").replace(",", "").strip()
            if re.match(r"^-?\d+(?:\.\d+)?$", p_raw):
                price_str = p_raw

        cb_minor: int | None = None
        if "cb" in col_map and len(row) > col_map["cb"] and row[col_map["cb"]].strip():
            try:
                cb_minor = _money_to_minor(row[col_map["cb"]])
            except Exception:
                cb_minor = None

        if mv_minor == 0 and Decimal(qty_str) > 0 and Decimal(price_str) > 0:
            mv_minor = int((Decimal(qty_str) * Decimal(price_str) * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if Decimal(price_str) == 0 and Decimal(qty_str) > 0 and mv_minor > 0:
            price_str = str((Decimal(mv_minor) / Decimal("100") / Decimal(qty_str)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))

        if mv_minor <= 0 and Decimal(qty_str) <= 0:
            continue

        holdings.append(
            {
                "symbol": sym,
                "name": sec_name,
                "asset_class": _infer_asset_class(sym, sec_name),
                "quantity_decimal": qty_str,
                "unit_price_decimal": price_str,
                "market_value_minor": mv_minor,
                "cost_basis_minor": cb_minor,
            }
        )
    return holdings


def _extract_pdf_holdings(content_bytes: bytes, extracted_text: str) -> list[dict[str, Any]]:
    """Extract holdings from PDF tables/lines or legacy extracted_text."""
    lines: list[str] = []
    tables: list[list[list[str]]] = []
    if len(content_bytes) > 0:
        try:
            lines, tables, _ = extract_pdf_layout_and_tables(content_bytes)
        except Exception:
            lines = extracted_text.splitlines()
    else:
        lines = extracted_text.splitlines()

    holdings: list[dict[str, Any]] = []
    seen_syms: set[str] = set()

    for tbl in tables:
        if len(tbl) < 2:
            continue
        csv_buf = io.StringIO()
        writer = csv.writer(csv_buf)
        writer.writerows(tbl)
        for h in _extract_csv_holdings(csv_buf.getvalue()):
            if h["symbol"] not in seen_syms:
                seen_syms.add(h["symbol"])
                holdings.append(h)

    for ln in lines:
        m = _HOLDING_LINE_RE.match(ln.strip())
        if not m:
            continue
        sym = m.group(1).strip().upper()
        if sym in seen_syms or sym in ("TOTAL", "CASH"):
            continue
        sec_name = m.group(2).strip()[:160] or sym
        qty_str = m.group(3).replace(",", "")
        price_str = m.group(4).replace(",", "")
        try:
            mv_minor = _money_to_minor(m.group(5))
            cb_minor = _money_to_minor(m.group(6)) if m.group(6) else None
        except Exception:
            continue
        seen_syms.add(sym)
        holdings.append(
            {
                "symbol": sym,
                "name": sec_name,
                "asset_class": _infer_asset_class(sym, sec_name),
                "quantity_decimal": qty_str,
                "unit_price_decimal": price_str,
                "market_value_minor": mv_minor,
                "cost_basis_minor": cb_minor,
            }
        )
    return holdings


_EQUITY_SKIP_ACTIONS = frozenset({
    "buy",
    "sell",
    "reinvest",
    "reinvest dividend",
    "reinvest shares",
    "dividend reinvestment",
    "buy to open",
    "sell to close",
    "short sell",
    "buy to cover",
})
_RSU_TX_TOKENS = (
    "lapse",
    "vest",
    "vesting",
    "stock plan",
    "restricted stock",
    "rsu",
    "gsu",
    "share deposit",
    "stock distribution",
    "equity award",
)
_DIV_TX_TOKENS = (
    "dividend",
    "interest",
    "qualified div",
    "non-qualified div",
    "cash dividend",
    "cap gain",
    "capital gain",
)
_CONTRIB_TX_TOKENS = (
    "deposit",
    "contribution",
    "transfer in",
    "wire in",
    "ach deposit",
    "electronic deposit",
    "cash receipt",
    "funding",
)


def _classify_inv_tx_category(desc_low: str) -> str | None:
    if any(tok in desc_low for tok in _RSU_TX_TOKENS) or _is_rsu_vest_text(desc_low):
        return "RSU / Equity Vesting"
    if any(tok in desc_low for tok in _DIV_TX_TOKENS) or re.search(r"\bdiv\b", desc_low):
        return "Dividends & Interest"
    if any(tok in desc_low for tok in _CONTRIB_TX_TOKENS):
        return "Investment Contribution"
    return None


def _extract_investment_transactions(
    content_bytes: bytes,
    extracted_text: str,
    filename: str,
    document_date: str,
) -> list[tuple[date, str, int, str]]:
    """Extract RSU vests, dividends/interest, and cash contributions from investment CSVs/PDFs."""
    txs: list[tuple[date, str, int, str]] = []
    doc_yr = date.fromisoformat(document_date).year
    is_xlsx = filename.lower().endswith(".xlsx")
    if is_xlsx and content_bytes:
        from app.services.xlsx_parser import xlsx_to_csv_bytes

        csv_text = xlsx_to_csv_bytes(content_bytes).decode("utf-8", errors="replace")
    else:
        csv_text = extracted_text or (content_bytes.decode("utf-8", errors="replace") if content_bytes else "")
    is_csv = filename.lower().endswith(".csv") or is_xlsx or (
        "," in csv_text[:400] and any(h in csv_text[:400].lower() for h in ("date", "action", "symbol", "ticker"))
    )

    if is_csv:
        try:
            rows = list(csv.reader(io.StringIO(csv_text)))
        except Exception:
            rows = []
        header_idx: int | None = None
        col_map: dict[str, int] = {}
        for idx, row in enumerate(rows):
            cells = [c.strip().lower() for c in row]
            date_col = next(
                (i for i, c in enumerate(cells) if c in ("date", "vest date", "transaction date", "trade date", "posted date", "settlement date")),
                None,
            )
            action_col = next(
                (i for i, c in enumerate(cells) if c in ("action", "type", "event", "transaction type", "activity")),
                None,
            )
            desc_col = next(
                (i for i, c in enumerate(cells) if c in ("description", "details", "memo", "security name")),
                None,
            )
            if date_col is not None and (action_col is not None or desc_col is not None):
                header_idx = idx
                col_map["date"] = date_col
                if action_col is not None:
                    col_map["action"] = action_col
                if desc_col is not None:
                    col_map["desc"] = desc_col
                sym_col = next((i for i, c in enumerate(cells) if c in ("symbol", "ticker", "ticker symbol")), None)
                if sym_col is not None:
                    col_map["symbol"] = sym_col
                qty_col = next((i for i, c in enumerate(cells) if c in ("quantity", "qty", "shares", "vested shares", "shares vested")), None)
                if qty_col is not None:
                    col_map["qty"] = qty_col
                price_col = next(
                    (i for i, c in enumerate(cells) if c in ("price", "fmv", "fair market value", "vest price", "unit price", "share price")),
                    None,
                )
                if price_col is not None:
                    col_map["price"] = price_col
                amt_col = next(
                    (i for i, c in enumerate(cells) if c in ("amount", "total", "gross value", "net value", "market value", "total value", "value", "proceeds")),
                    None,
                )
                if amt_col is not None:
                    col_map["amount"] = amt_col
                break

        if header_idx is not None:
            for row in rows[header_idx + 1 :]:
                if len(row) <= col_map["date"]:
                    continue
                raw_dt = row[col_map["date"]].strip()
                dt_iso = _parse_short_date(raw_dt, doc_yr) or _parse_flexible_date(raw_dt)
                if not dt_iso:
                    continue
                action_str = row[col_map["action"]].strip() if "action" in col_map and len(row) > col_map["action"] else ""
                desc_str = row[col_map["desc"]].strip() if "desc" in col_map and len(row) > col_map["desc"] else ""
                sym_str = row[col_map["symbol"]].strip().upper() if "symbol" in col_map and len(row) > col_map["symbol"] else ""

                parts = [p for p in (action_str, sym_str, desc_str) if p]
                combined_desc = " ".join(parts)[:160]
                if not combined_desc:
                    continue

                action_low = action_str.lower().strip()
                if action_low in _EQUITY_SKIP_ACTIONS or _is_equity_trade_text(combined_desc) or is_balance_or_summary_row(combined_desc):
                    continue

                amt_minor = 0
                if "amount" in col_map and len(row) > col_map["amount"] and row[col_map["amount"]].strip():
                    try:
                        amt_minor = abs(_money_to_minor(row[col_map["amount"]]))
                    except Exception:
                        amt_minor = 0
                if amt_minor == 0 and "qty" in col_map and "price" in col_map and len(row) > max(col_map["qty"], col_map["price"]):
                    q_raw = row[col_map["qty"]].replace(",", "").strip()
                    p_raw = row[col_map["price"]].replace("$", "").replace(",", "").strip()
                    if re.match(r"^-?\d+(?:\.\d+)?$", q_raw) and re.match(r"^-?\d+(?:\.\d+)?$", p_raw):
                        qty_dec = abs(Decimal(q_raw))
                        price_dec = abs(Decimal(p_raw))
                        if qty_dec > 0 and price_dec > 0:
                            amt_minor = int((qty_dec * price_dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                if amt_minor <= 0:
                    continue

                cat_name = _classify_inv_tx_category(combined_desc.lower())
                if cat_name is not None:
                    txs.append((date.fromisoformat(dt_iso), combined_desc, amt_minor, cat_name))
            return txs

    # PDF / text mode
    line_re = re.compile(r"^\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+(.+)$")
    shares_price_re = re.compile(r"(\d+(?:\.\d+)?)\s*(?:shares?|shs?)?\s*@\s*\$?([\d,]+\.\d{2,4})", re.IGNORECASE)
    for ln in extracted_text.splitlines():
        m = line_re.match(ln.strip())
        if not m:
            continue
        dt_iso = _parse_short_date(m.group(1), doc_yr) or _parse_flexible_date(m.group(1))
        rest = m.group(2).strip()[:160]
        if not dt_iso or not rest:
            continue
        if is_balance_or_summary_row(rest) or _is_equity_trade_text(rest):
            continue
        if re.search(r"\b(?:buy|sell|reinvest(?:ment)?)\b", rest, re.IGNORECASE):
            continue

        amt_minor = _last_money_on_line(rest) or 0
        if amt_minor == 0:
            sp_m = shares_price_re.search(rest)
            if sp_m:
                qty_dec = Decimal(sp_m.group(1))
                price_dec = Decimal(sp_m.group(2).replace(",", ""))
                amt_minor = int((qty_dec * price_dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if amt_minor <= 0:
            continue

        cat_name = _classify_inv_tx_category(rest.lower())
        if cat_name is not None:
            txs.append((date.fromisoformat(dt_iso), rest, amt_minor, cat_name))
    return txs


def _ingest_extracted_txs(
    db: Session,
    ctx: ViewerContext,
    acc: Account,
    filename: str,
    extracted_txs: list[tuple[date, str, int, str | None]],
    stmt_kind: str = "bank",
    skip_equity_trades: bool = False,
) -> int:
    """Idempotently insert or update extracted transactions for an owned account."""
    cat_cache = {
        c.name.strip().lower(): c
        for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
    }
    existing_tx_by_fp = {
        tx.idempotency_fingerprint: tx
        for tx in db.scalars(select(Transaction).where(Transaction.account_id == acc.id))
    }
    inserted_cnt = 0
    for idx, (dt, desc, raw_amt, csv_cat) in enumerate(extracted_txs[:1000]):
        if skip_equity_trades and _is_equity_trade_text(desc):
            continue
        amt = _normalize_cc_amount(raw_amt, desc, stmt_kind) if stmt_kind == "credit_card" else raw_amt
        fp_raw = compute_idempotency_fingerprint(acc.id, dt, raw_amt, desc, idx)
        fp_norm = compute_idempotency_fingerprint(acc.id, dt, amt, desc, idx)
        cat_name = csv_cat or suggest_category(desc, amt)
        cat = _resolve_or_create_category(db, ctx.household_id, cat_name, amt > 0, cat_cache)

        existing_tx = existing_tx_by_fp.get(fp_norm) or existing_tx_by_fp.get(fp_raw)
        if existing_tx is not None:
            if (existing_tx.notes or "").startswith("Auto-fed from "):
                if existing_tx.category_id is None:
                    existing_tx.category_id = cat.id
                if stmt_kind == "credit_card" and existing_tx.amount_minor != amt:
                    existing_tx.amount_minor = amt
            continue

        tx = Transaction(
            household_id=ctx.household_id,
            account_id=acc.id,
            idempotency_fingerprint=fp_norm,
            posted_date=dt,
            amount_minor=amt,
            currency=acc.currency or "USD",
            status="posted",
            merchant_raw=desc,
            merchant_normalized=desc,
            description_raw=desc,
            category_id=cat.id,
            notes=f"Auto-fed from {filename} ({cat.name})",
        )
        db.add(tx)
        existing_tx_by_fp[fp_norm] = tx
        inserted_cnt += 1
    return inserted_cnt


def _match_owned_account(
    db: Session,
    ctx: ViewerContext,
    classes: tuple[str, ...],
    haystack: str,
    linked_account_id: str | None = None,
    *,
    include_hsa_529: bool = False,
) -> Account | None:
    def _is_hsa_529(a: Account) -> bool:
        sub = (a.account_subtype or "").lower()
        hay = f"{a.name} {a.institution_id or ''}".lower()
        return sub in ("hsa", "529") or any(tok in hay for tok in ("hsa", "healthequity", "my529", "529"))

    visible = [
        a
        for a in db.scalars(
            select(Account).where(
                and_(
                    Account.household_id == ctx.household_id,
                    or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                    Account.is_active.is_(True),
                    Account.is_hidden.is_(False),
                )
            )
        )
        if (a.account_class or "").lower() in classes or (include_hsa_529 and _is_hsa_529(a))
    ]
    if not visible:
        return None
    visible.sort(key=lambda a: (0 if a.owner_user_id == ctx.user_id else 1, a.name.lower()))

    if linked_account_id:
        for acc in visible:
            if acc.id == linked_account_id:
                return acc
    elif "investment" in classes or "retirement" in classes:
        from app.services.portfolio_math import _classify_portfolio_account_type

        low_guard = haystack.lower()
        if any(tok in low_guard for tok in ("my529", "utah educational", "uesp", "529 plan", "college savings")):
            visible = [a for a in visible if _classify_portfolio_account_type(a) == "education"]
        elif any(tok in low_guard for tok in ("healthequity", "health savings")):
            visible = [a for a in visible if _classify_portfolio_account_type(a) == "hsa"]
        if not visible:
            return None

    for acc in visible:
        mask = (acc.mask_last4 or "").strip()
        if len(mask) == 4 and mask.isdigit():
            if re.search(
                rf"(?:ending\s+in|acct|account|card|statements-|x+|\*+|\.\.\.|[_-])\s*{re.escape(mask)}(?:\b|[_-])",
                haystack,
                re.IGNORECASE,
            ) or (f"...{mask}" in haystack or f"*{mask}" in haystack):
                return acc

    low = haystack.lower()
    for acc in visible:
        if acc.name.lower() in low:
            return acc
    inst = detect_institution(haystack)
    for acc in visible:
        if (inst and acc.institution_id and acc.institution_id.lower() == inst) or (
            inst and inst in acc.name.lower()
        ):
            return acc

    if len(visible) == 1:
        return visible[0]
    return None


def _resolve_partner(
    db: Session,
    ctx: ViewerContext,
    filename: str,
    extracted_text: str,
    default_user_id: str | None = None,
) -> User | None:
    users = list(db.scalars(select(User).where(User.household_id == ctx.household_id)))
    if len(users) > 1:
        haystack = f"{filename} {extracted_text[:2000]}"
        for u in users:
            name = (u.display_name or "").strip()
            if name and re.search(rf"\b{re.escape(name)}\b", haystack, re.IGNORECASE):
                return u
    target_id = default_user_id or ctx.user_id
    return next((u for u in users if u.id == target_id), None)


def route_uploaded_document(
    db: Session,
    ctx: ViewerContext,
    *,
    category: str,
    filename: str,
    content_bytes: bytes,
    extracted_text: str,
    document_date: str,
    structured_summary: dict[str, Any] | None = None,
    owner_user_id: str | None = None,
    linked_account_id: str | None = None,
    source_document_id: str | None = None,
    source_document_title: str | None = None,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Deterministically extract and auto-feed uploaded documents into Tax, Cashflow, Portfolio, and Transactions."""
    routed: list[str] = ["rag"]
    clarifications: list[str] = []
    summary: dict[str, Any] = dict(structured_summary or {})
    effective_link_id = linked_account_id or summary.get("linked_account_id")

    if category == "paystubs_w2":
        if len(content_bytes) > 0 and filename.lower().endswith(".pdf"):
            parsed = parse_paystub_pdf(content_bytes)
        else:
            parsed = _extract_text_paystub_fields(extracted_text)

        gross = int(parsed.get("ytd_gross_minor") or 0)
        reg = int(parsed.get("ytd_regular_minor") or 0)
        if gross > 0 or reg > 0:
            pay_dt = date.fromisoformat(str(parsed.get("pay_date") or document_date))
            tax_yr = int(parsed.get("tax_year") or pay_dt.year)
            employer = parsed.get("employer_name") or "Employer"
            partner = _resolve_partner(db, ctx, filename, extracted_text, default_user_id=owner_user_id)
            partner_id = partner.id if partner is not None else (owner_user_id or ctx.user_id)

            existing = db.scalar(
                select(PaystubSnapshot).where(
                    and_(
                        PaystubSnapshot.household_id == ctx.household_id,
                        PaystubSnapshot.partner_user_id == partner_id,
                        PaystubSnapshot.pay_date == pay_dt,
                    )
                )
            )
            stub = existing or PaystubSnapshot(
                household_id=ctx.household_id,
                partner_user_id=partner_id,
                tax_year=tax_yr,
                source_type="paystub_pdf" if filename.lower().endswith(".pdf") else "manual",
                employer_name=employer,
                pay_date=pay_dt,
            )
            stub.employer_name = employer
            stub.tax_year = tax_yr
            stub.ytd_gross_minor = gross or reg
            stub.ytd_fed_withheld_minor = int(parsed.get("ytd_fed_withheld_minor") or 0)
            stub.ytd_ca_withheld_minor = int(parsed.get("ytd_ca_withheld_minor") or 0)
            stub.ytd_pretax_401k_minor = int(parsed.get("ytd_pretax_401k_minor") or 0)
            stub.ytd_pretax_hsa_minor = int(parsed.get("ytd_pretax_hsa_minor") or 0)
            stub.ytd_529_minor = int(parsed.get("ytd_529_minor") or 0)
            stub.pay_periods_per_year = int(parsed.get("pay_periods_per_year") or 24)
            stub.periods_elapsed = int(parsed.get("periods_elapsed") or 1)
            stub.is_full_year_summary = bool(parsed.get("is_full_year_summary", False))
            stub.total_hours_decimal = parsed.get("total_hours_decimal")
            stub.ytd_regular_minor = reg
            stub.ytd_bonus_minor = int(parsed.get("ytd_bonus_minor") or 0)
            stub.ytd_rsu_minor = int(parsed.get("ytd_rsu_minor") or 0)
            stub.ytd_hsa_er_seed_minor = int(parsed.get("ytd_hsa_er_seed_minor") or 0)
            stub.ytd_imputed_minor = int(parsed.get("ytd_imputed_minor") or 0)
            stub.ytd_employer_401k_match_minor = int(parsed.get("ytd_employer_401k_match_minor") or 0)
            stub.ytd_aftertax_401k_minor = int(parsed.get("ytd_aftertax_401k_minor") or 0)
            stub.ytd_pretax_health_fsa_minor = int(parsed.get("ytd_pretax_health_fsa_minor") or 0)
            stub.ytd_rsu_offset_minor = int(parsed.get("ytd_rsu_offset_minor") or 0)
            stub.ytd_medicare_withheld_minor = int(parsed.get("ytd_medicare_withheld_minor") or 0)
            stub.ytd_ss_withheld_minor = int(parsed.get("ytd_ss_withheld_minor") or 0)
            stub.ytd_ca_vpdi_withheld_minor = int(parsed.get("ytd_ca_vpdi_withheld_minor") or 0)
            stub.ytd_employer_401k_match_minor = int(parsed.get("ytd_employer_401k_match_minor") or 0)
            if source_document_id is not None:
                stub.source_document_id = source_document_id
            if source_document_title is not None:
                stub.source_document_title = source_document_title[:240]
            if parsed.get("breakdown"):
                stub.breakdown_json = json.dumps(parsed["breakdown"])
            if existing is None:
                db.add(stub)
            db.flush()

            if partner is not None:
                ann_gross = _annualize_paystub_gross(parsed)
                _upsert_cashflow_w2_income(
                    db,
                    ctx.household_id,
                    partner,
                    ann_gross,
                    tax_year=tax_yr,
                    pay_date_iso=pay_dt.isoformat(),
                )

            routed.extend(["tax", "cashflow", "forecast"])
            summary.update(
                {
                    "employer_name": employer,
                    "ytd_gross_minor": stub.ytd_gross_minor,
                    "ytd_fed_withheld_minor": stub.ytd_fed_withheld_minor,
                    "ytd_ca_withheld_minor": stub.ytd_ca_withheld_minor,
                    "ytd_pretax_401k_minor": stub.ytd_pretax_401k_minor,
                }
            )
        else:
            clarifications.append(f"Could not extract gross pay from '{filename}'. Review or enter paystub figures on Taxes.")

    elif category == "tax_returns":
        from app.services.tax_packet_parser import parse_tax_packet, strip_subdoc_full_text

        packet = parse_tax_packet(
            filename,
            content_bytes,
            extracted_text,
            document_title=source_document_title or filename,
        )
        filing_year = int(packet["tax_year"])
        actuals = packet["actuals"]
        fed_tax = int(actuals.get("fed_total_tax_minor") or 0)
        ca_tax = int(actuals.get("ca_total_tax_minor") or 0)
        itemized = int(actuals.get("fed_deduction_minor") or actuals.get("mortgage_interest_minor") or 0)

        prof_curr = db.scalar(
            select(TaxProfile).where(and_(TaxProfile.household_id == ctx.household_id, TaxProfile.tax_year == filing_year))
        )
        if prof_curr is None:
            prof_curr = TaxProfile(household_id=ctx.household_id, tax_year=filing_year, filing_status="mfj", state="CA")
            db.add(prof_curr)
            db.flush()
        if itemized > 0 and prof_curr.itemized_deductions_minor == 0:
            prof_curr.itemized_deductions_minor = itemized

        next_yr = filing_year + 1
        prof_next = db.scalar(
            select(TaxProfile).where(and_(TaxProfile.household_id == ctx.household_id, TaxProfile.tax_year == next_yr))
        )
        if prof_next is None:
            prof_next = TaxProfile(household_id=ctx.household_id, tax_year=next_yr, filing_status="mfj", state="CA")
            db.add(prof_next)
            db.flush()
        if fed_tax > 0:
            prof_next.prior_year_fed_tax_minor = fed_tax
        if ca_tax > 0:
            prof_next.prior_year_ca_tax_minor = ca_tax

        routed.append("tax")
        summary.update(
            {
                "tax_year": filing_year,
                "tax_packet": strip_subdoc_full_text(packet),
                "prior_year_fed_tax_minor": fed_tax,
                "prior_year_ca_tax_minor": ca_tax,
            }
        )

    elif category == "portfolio_statements":
        parsed_stmt, found = extract_statement_fields(extracted_text)
        acc = _match_owned_account(
            db,
            ctx,
            ("investment", "retirement"),
            f"{filename}\n{extracted_text[:2000]}",
            linked_account_id=effective_link_id,
            include_hsa_529=True,
        )
        if acc is None and effective_link_id:
            acc = db.scalar(
                select(Account).where(
                    and_(
                        Account.id == effective_link_id,
                        Account.household_id == ctx.household_id,
                        or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                        Account.is_active.is_(True),
                        Account.is_hidden.is_(False),
                    )
                )
            )
        is_xlsx = filename.lower().endswith(".xlsx")
        csv_source_text = extracted_text
        if is_xlsx and content_bytes:
            from app.services.xlsx_parser import xlsx_to_csv_bytes

            csv_source_text = xlsx_to_csv_bytes(content_bytes).decode("utf-8", errors="replace")
        is_csv = filename.lower().endswith(".csv") or is_xlsx or (
            "," in csv_source_text[:400] and any(h in csv_source_text[:400].lower() for h in ("symbol", "ticker"))
        )
        holdings = _extract_csv_holdings(csv_source_text) if is_csv else _extract_pdf_holdings(content_bytes, extracted_text)
        is_my529 = (
            detect_institution(f"{filename}\n{extracted_text[:2000]}") == "my529"
            or any(tok in f"{filename}\n{extracted_text[:2000]}".lower() for tok in ("my529", "utah educational", "uesp"))
            or (
                acc is not None
                and ("my529" in (acc.institution_id or "").lower() or "529" in (acc.name or "").lower())
            )
        )
        if is_my529 and not is_csv:
            from app.services.statement_scanner import extract_my529_statement_holdings

            pdf_tables: list[list[list[str]]] = []
            if content_bytes:
                try:
                    _, pdf_tables, _ = extract_pdf_layout_and_tables(content_bytes)
                except Exception:
                    pdf_tables = []
            my529_holdings = extract_my529_statement_holdings(
                extracted_text,
                tables=pdf_tables,
                ending_value_minor=parsed_stmt.get("ending_value_minor"),
            )
            if my529_holdings:
                holdings = my529_holdings
        extracted_inv_txs = _extract_investment_transactions(content_bytes, extracted_text, filename, document_date)
        end_val = parsed_stmt.get("ending_value_minor")
        if (end_val is None or end_val == 0) and holdings:
            end_val = sum(h["market_value_minor"] for h in holdings)
        beg_val = parsed_stmt.get("beginning_value_minor")

        if acc is not None and (found or end_val is not None or len(holdings) > 0 or len(extracted_inv_txs) > 0):
            prev_bal = acc.current_balance_minor
            p_end = date.fromisoformat(str(parsed_stmt.get("period_end") or document_date))
            p_end_iso = p_end.isoformat()
            p_start = p_end.replace(day=1)

            inserted_cnt = 0
            plaid_tx_start = get_plaid_tx_coverage_start(db, acc)
            if plaid_tx_start is not None and extracted_inv_txs:
                kept_inv_txs = [tx for tx in extracted_inv_txs if tx[0] < plaid_tx_start]
                skipped_plaid_covered = len(extracted_inv_txs) - len(kept_inv_txs)
                extracted_inv_txs = kept_inv_txs
                if skipped_plaid_covered > 0:
                    summary["skipped_plaid_covered_txns"] = skipped_plaid_covered
                    summary["plaid_tx_coverage_start"] = plaid_tx_start.isoformat()
            if extracted_inv_txs:
                inserted_cnt = _ingest_extracted_txs(
                    db,
                    ctx,
                    acc,
                    filename,
                    [(dt, desc, amt, cat_name) for dt, desc, amt, cat_name in extracted_inv_txs],
                    stmt_kind="investment",
                    skip_equity_trades=True,
                )
                if inserted_cnt > 0:
                    match_internal_transfers(db, ctx)
                    from app.services.rules_service import apply_rules

                    apply_rules(db, ctx, dry_run=False)
                routed.extend(["transactions", "cashflow"])
                summary["ingested_txns"] = inserted_cnt

            if end_val is None and not found and not holdings:
                end = 0
                beg = 0
            else:
                beg = int(beg_val if beg_val is not None else (end_val if end_val is not None else prev_bal))
                end = int(end_val if end_val is not None else beg)
            contrib = int(parsed_stmt.get("net_contributions_minor") or 0)
            div = int(parsed_stmt.get("dividends_minor") or 0)
            organic = end - beg - contrib
            denom = max(Decimal("1"), Decimal(beg) + Decimal(contrib) / Decimal("2"))
            growth_bps = int((Decimal(organic) * Decimal("10000") / denom).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

            # Upsert extracted Security + Holding rows (only overwrite if p_end >= existing.as_of)
            for h_item in holdings:
                sec = db.scalar(select(Security).where(Security.symbol == h_item["symbol"]))
                if sec is None:
                    sec = Security(
                        symbol=h_item["symbol"],
                        name=h_item["name"],
                        asset_class=h_item["asset_class"],
                        currency="USD",
                    )
                    db.add(sec)
                    db.flush()
                existing_h = db.scalar(
                    select(Holding).where(and_(Holding.account_id == acc.id, Holding.security_id == sec.id))
                )
                if existing_h is None:
                    db.add(
                        Holding(
                            account_id=acc.id,
                            security_id=sec.id,
                            quantity_decimal=h_item["quantity_decimal"],
                            unit_price_decimal=h_item["unit_price_decimal"],
                            market_value_minor=h_item["market_value_minor"],
                            cost_basis_minor=h_item["cost_basis_minor"],
                            cost_basis_method="statement",
                            as_of=p_end_iso,
                            quote_source="statement",
                        )
                    )
                elif not existing_h.as_of or p_end_iso >= existing_h.as_of[:10]:
                    existing_h.quantity_decimal = h_item["quantity_decimal"]
                    existing_h.unit_price_decimal = h_item["unit_price_decimal"]
                    existing_h.market_value_minor = h_item["market_value_minor"]
                    if h_item["cost_basis_minor"] is not None:
                        existing_h.cost_basis_minor = h_item["cost_basis_minor"]
                    existing_h.as_of = p_end_iso

            skip_zero_stmt = (end <= 0 and (prev_bal > 0 or inserted_cnt > 0)) or (
                inserted_cnt > 0 and (end_val is None or end_val <= 0)
            )
            if not skip_zero_stmt:
                existing_stmt = db.scalar(
                    select(PortfolioStatement).where(
                        and_(PortfolioStatement.account_id == acc.id, PortfolioStatement.period_end == p_end)
                    )
                )
                if existing_stmt is not None:
                    existing_stmt.beginning_value_minor = beg
                    existing_stmt.ending_value_minor = end
                    existing_stmt.net_contributions_minor = contrib
                    existing_stmt.dividends_minor = div
                    existing_stmt.organic_growth_minor = organic
                    existing_stmt.growth_bps = growth_bps
                else:
                    db.add(
                        PortfolioStatement(
                            household_id=ctx.household_id,
                            account_id=acc.id,
                            period_start=p_start,
                            period_end=p_end,
                            beginning_value_minor=beg,
                            ending_value_minor=end,
                            net_contributions_minor=contrib,
                            dividends_minor=div,
                            organic_growth_minor=organic,
                            growth_bps=growth_bps,
                            source_type="pdf" if filename.lower().endswith(".pdf") else "csv",
                        )
                    )
                db.flush()

                latest_stmt = db.scalar(
                    select(PortfolioStatement)
                    .where(PortfolioStatement.account_id == acc.id)
                    .order_by(PortfolioStatement.period_end.desc())
                    .limit(1)
                )
                if _can_update_live_balance_from_doc(acc, end) and (
                    latest_stmt is None or p_end >= latest_stmt.period_end
                ):
                    acc.current_balance_minor = end

                if not (end <= 0 and prev_bal > 0) and not (is_plaid_linked_account(acc) and p_end >= date.today()):
                    existing_snap = db.scalar(
                        select(BalanceSnapshot).where(
                            and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == p_end)
                        )
                    )
                    if existing_snap is not None:
                        if (existing_snap.source or "") not in ("manual", "manual_verified", "plaid", "sync"):
                            existing_snap.balance_minor = end
                            existing_snap.source = "statement"
                    else:
                        db.add(BalanceSnapshot(account_id=acc.id, snapshot_date=p_end, balance_minor=end, source="statement"))
            routed.extend(["portfolio", "overview"])
            summary.pop("suggested_account", None)
            summary.update({"account_id": acc.id, "ending_value_minor": end, "holdings_count": len(holdings)})
        elif acc is None:
            summary["suggested_account"] = infer_account_from_document(filename, extracted_text, category)
            clarifications.append(f"Could not match '{filename}' to an investment account. Link it under Accounts / Portfolio.")
        else:
            clarifications.append(f"No ending balance detected in '{filename}'. Confirm statement values in Portfolio.")

    elif category == "bank_credit_statements":
        acc = _match_owned_account(
            db,
            ctx,
            ("depository", "credit", "liability", "credit_card"),
            f"{filename}\n{extracted_text[:2000]}",
            linked_account_id=effective_link_id,
        )
        if acc is None and effective_link_id:
            acc = _match_owned_account(
                db,
                ctx,
                ("investment", "retirement"),
                f"{filename}\n{extracted_text[:2000]}",
                linked_account_id=effective_link_id,
            )
        parsed_stmt, _ = extract_statement_fields(extracted_text)
        extracted_txs: list[tuple[date, str, int, str | None]] = []
        is_inv_acc = acc is not None and (acc.account_class or "").lower() in ("investment", "retirement")
        is_xlsx = filename.lower().endswith(".xlsx")
        is_csv = filename.lower().endswith(".csv") or is_xlsx or (
            "," in extracted_text[:400] and any(h in extracted_text[:400].lower() for h in ("date", "description", "amount"))
        )
        balance_entries: list[tuple[date, int]] = []
        if is_inv_acc:
            inv_txs = _extract_investment_transactions(content_bytes, extracted_text, filename, document_date)
            extracted_txs.extend((dt, desc, amt, cat_name) for dt, desc, amt, cat_name in inv_txs)
        if not extracted_txs and is_csv:
            if is_xlsx and content_bytes:
                from app.services.xlsx_parser import xlsx_to_csv_bytes

                csv_bytes = xlsx_to_csv_bytes(content_bytes)
                csv_cat_text = csv_bytes.decode("utf-8", errors="replace")
            else:
                csv_bytes = content_bytes if len(content_bytes) > 0 else extracted_text.encode("utf-8")
                csv_cat_text = extracted_text
            try:
                parsed_rows, _warns = _parse_csv_bytes(csv_bytes, acc.id if acc else "pending", "generic_csv", None)
                cat_map = _extract_csv_category_map(csv_cat_text)
                for r_idx, pr in enumerate(parsed_rows):
                    if is_inv_acc and _is_equity_trade_text(pr.description_raw):
                        continue
                    extracted_txs.append((pr.posted_date, pr.description_raw[:160], pr.amount_minor, cat_map.get(r_idx)))
            except Exception:
                extracted_txs = []
        elif not extracted_txs:
            from app.services.statement_scanner import is_account_balance_row

            tx_re = re.compile(
                r"^\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+(.+?)\s+([+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?)(?:\s+([+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?))?\s*$"
            )
            doc_yr = date.fromisoformat(document_date).year
            for ln in extracted_text.splitlines():
                m = tx_re.match(ln.strip())
                if m:
                    dt_iso = _parse_short_date(m.group(1), doc_yr)
                    if dt_iso:
                        try:
                            desc_str = m.group(2).strip()[:160]
                            amt = _money_to_minor(m.group(3))
                            if is_account_balance_row(desc_str):
                                balance_entries.append((date.fromisoformat(dt_iso), abs(amt)))
                            elif not is_balance_or_summary_row(desc_str):
                                if is_inv_acc and _is_equity_trade_text(desc_str):
                                    continue
                                extracted_txs.append((date.fromisoformat(dt_iso), desc_str, amt, None))
                        except Exception:
                            pass

        end_val = parsed_stmt.get("ending_value_minor")
        if acc is not None and (extracted_txs or end_val is not None or balance_entries):
            prev_bal = acc.current_balance_minor
            plaid_tx_start = get_plaid_tx_coverage_start(db, acc)
            if plaid_tx_start is not None and extracted_txs:
                kept_txs = [tx for tx in extracted_txs if tx[0] < plaid_tx_start]
                skipped_plaid_covered = len(extracted_txs) - len(kept_txs)
                extracted_txs = kept_txs
                if skipped_plaid_covered > 0:
                    summary["skipped_plaid_covered_txns"] = skipped_plaid_covered
                    summary["plaid_tx_coverage_start"] = plaid_tx_start.isoformat()
            stmt_kind = (
                "credit_card"
                if (acc.account_class or "").lower() in ("credit", "liability", "credit_card")
                or detect_statement_kind(extracted_text) == "credit_card"
                else "bank"
            )
            inserted_cnt = _ingest_extracted_txs(
                db,
                ctx,
                acc,
                filename,
                extracted_txs,
                stmt_kind=stmt_kind,
                skip_equity_trades=is_inv_acc,
            )
            for b_dt, b_amt in balance_entries:
                if (b_amt <= 0 and prev_bal > 0) or (is_plaid_linked_account(acc) and b_dt >= date.today()):
                    continue
                existing_bsnap = db.scalar(
                    select(BalanceSnapshot).where(
                        and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == b_dt)
                    )
                )
                if existing_bsnap is not None:
                    if (existing_bsnap.source or "") not in ("manual", "manual_verified", "plaid", "sync"):
                        existing_bsnap.balance_minor = int(b_amt)
                        existing_bsnap.source = "statement"
                else:
                    db.add(
                        BalanceSnapshot(
                            account_id=acc.id,
                            snapshot_date=b_dt,
                            balance_minor=int(b_amt),
                            source="statement",
                        )
                    )
                    db.flush()
            if end_val is not None:
                p_end = date.fromisoformat(document_date)
                end_minor = int(end_val)
                if _can_update_live_balance_from_doc(acc, end_minor):
                    acc.current_balance_minor = end_minor
                if not (end_minor <= 0 and prev_bal > 0) and not (is_plaid_linked_account(acc) and p_end >= date.today()):
                    existing_snap = db.scalar(
                        select(BalanceSnapshot).where(
                            and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == p_end)
                        )
                    )
                    if existing_snap is not None:
                        if (existing_snap.source or "") not in ("manual", "manual_verified", "plaid", "sync"):
                            existing_snap.balance_minor = end_minor
                            existing_snap.source = "statement"
                    else:
                        db.add(
                            BalanceSnapshot(
                                account_id=acc.id,
                                snapshot_date=p_end,
                                balance_minor=end_minor,
                                source="statement",
                            )
                        )
            if inserted_cnt > 0:
                match_internal_transfers(db, ctx)
                from app.services.rules_service import apply_rules

                apply_rules(db, ctx, dry_run=False)
            routed.extend(["transactions", "cashflow", "overview"])
            summary.pop("suggested_account", None)
            summary.update({"account_id": acc.id, "ingested_txns": inserted_cnt, "ending_value_minor": end_val})
        else:
            sr = _extract_spending_report(filename, extracted_text)
            if not extracted_txs and sr is not None:
                _upsert_cashflow_everyday_expenses(db, ctx.household_id, sr)
                routed.extend(["cashflow", "overview"])
                summary["spending_report"] = sr
                summary.pop("suggested_account", None)
                if acc is not None:
                    summary["account_id"] = acc.id
            else:
                summary["suggested_account"] = infer_account_from_document(filename, extracted_text, category)
                clarifications.append(
                    f"Could not auto-link '{filename}' to a bank or card account. Link an account directly on this document card."
                )

    summary["_pipeline"] = {"routed_targets": routed, "pending_clarifications": clarifications}
    return routed, clarifications, summary
