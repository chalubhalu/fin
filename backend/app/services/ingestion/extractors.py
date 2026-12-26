"""Pure document extractors & classifiers (V36-BE-02, split from document_pipeline.py)."""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any


from app.services.import_service import _extract_col, _parse_amount_minor
from app.services.pdf_parser import _money_to_minor, _parse_flexible_date, extract_pdf_layout_and_tables
from app.services.portfolio_math import _is_equity_trade_text, _is_rsu_vest_text
from app.services.statement_scanner import (
    _HOLDING_LINE_RE,
    _parse_short_date,
    detect_institution,
    detect_statement_kind,
    is_balance_or_summary_row,
)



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


def _normalize_cc_amount(amt: int, desc: str, stmt_kind: str) -> int:
    if stmt_kind == "credit_card":
        low = desc.lower()
        is_payment_or_credit = any(k in low for k in ("payment", "credit", "refund", "autopay", "thank you"))
        if amt > 0 and not is_payment_or_credit:
            return -amt
        if amt < 0 and is_payment_or_credit:
            return -amt
    return amt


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
    "marcus": "Marcus",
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


def detect_deposit_bank(filename: str, text: str) -> str | None:
    """Identify a deposit export from its metadata, never a transfer's payee."""
    org = re.search(r"<ORG>\s*([^<\r\n]+)", text[:4096], re.IGNORECASE)
    first = text[:1024].lstrip("\ufeff \r\n").partition("\n")[0].partition("\r")[0]
    source = org.group(1) if org else first.split(",", 1)[0].strip('"')
    for label in (source, filename):
        match = re.match(r"(sofi|marcus)(?![a-z0-9])", label.strip(), re.IGNORECASE)
        if match:
            return match.group(1).lower()
    # SoFi's activity export can start directly with the column names.
    headers = {h.strip().lower() for h in next(csv.reader([first]), [])}
    if {"date", "description", "type", "amount", "current balance", "status"} <= headers:
        return "sofi"
    return None


def deposit_csv_amount(row: dict[str, str], amount: str | None) -> tuple[int | None, str]:
    """Resolve SoFi and Marcus signed amounts or separate debit and credit columns."""
    if amount is not None:
        cents = _parse_amount_minor(amount)
        direction = _extract_col(row, ("Type", "Transaction Type")) or ""
        if direction.strip().lower() in ("debit", "withdrawal", "transfer out"):
            cents = -abs(cents)
        return cents, ""
    debit = _extract_col(row, ("Debit", "Withdrawal", "Withdrawals", "Outflow"))
    credit = _extract_col(row, ("Credit", "Deposit", "Deposits", "Inflow"))
    if not (debit or credit):
        return None, "missing amount/debit/credit"
    outflow = abs(_parse_amount_minor(debit)) if debit else 0
    inflow = _parse_amount_minor(credit) if credit else 0
    if outflow and inflow:
        return None, "ambiguous debit and credit"
    return inflow - outflow, ""


def infer_account_from_document(filename: str, extracted_text: str, category: str) -> dict[str, Any]:
    """Infer institution, mask_last4, account_class, account_type, and display name from a statement."""
    haystack = f"{filename}\n{extracted_text[:3000]}"
    mask = _extract_mask_last4(haystack)
    bank = detect_deposit_bank(filename, extracted_text) if category == "bank_credit_statements" else None
    inst_id = bank or detect_institution(haystack) or "custom"
    inst_label = _INSTITUTION_LABELS.get(inst_id)

    low = haystack.lower()
    if category == "portfolio_statements":
        acc_class = "investment"
        acc_type = (
            "retirement"
            if re.search(r"\b401\(?k\)?\b|\bira\b|\broth(?:\s+ira)?\b", low)
            else "brokerage"
        )
        fallback_label = "Account"
    elif bank:
        acc_class = "depository"
        ofx_type = re.search(r"<accttype>\s*(checking|savings)\b", low)
        label = filename.lower() + " " + extracted_text.lower().partition("\n")[0]
        if ofx_type:
            acc_type = ofx_type.group(1)
        else:
            acc_type = "savings" if bank == "marcus" or "savings" in label else "checking"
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


