"""Hardened local-only PDF extractor using pdfplumber + pypdf for Paystubs (including Google UKG spatial multi-column tables) and Statements (v0.13.0)."""

from __future__ import annotations

import io
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

import pdfplumber
from pypdf import PdfReader

from app.errors import ApiError

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PDF_PAGES = 25

_MONEY_RE = re.compile(r"\(?\$?\s*-?[\d,]+\.\d{2}(?!\d)\)?")
_LONG_DECIMAL_HOURS_RE = re.compile(r"(?<!\$)\b[\d,]+\.\d{4,6}\b")
_HOURS_RE = re.compile(r"^[\d,]+\.\d{2,6}$")


def _money_to_minor(raw: str) -> int:
    cleaned = raw.replace("$", "").replace(",", "").replace(" ", "").strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    dec = Decimal(cleaned)
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _normalize_cell_label(raw: str) -> str:
    s = re.sub(r"[\u2010-\u2015\u2212\ufffd]", "-", raw)
    s = re.sub(r"-\s*\n\s*", "-", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _parse_flexible_date(raw: str) -> str | None:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def validate_pdf_bytes(content: bytes) -> None:
    """Enforce <= 10 MB and %PDF- magic bytes."""
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "PDF file exceeds 10 MB limit.", status_code=413)
    if not content.startswith(b"%PDF-"):
        raise ApiError("PARSE_ERROR", "Invalid PDF header (missing %PDF- magic bytes).", status_code=422)
    try:
        PdfReader(io.BytesIO(content), strict=False)
    except Exception as exc:
        raise ApiError("PARSE_ERROR", f"Unable to read PDF: {type(exc).__name__}", status_code=422)


def extract_pdf_text(content: bytes) -> str:
    """Strictly validate PDF magic bytes and size; extract layout text in memory."""
    validate_pdf_bytes(content)
    chunks: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                txt = page.extract_text(layout=True) or page.extract_text() or ""
                if txt:
                    chunks.append(txt)
    except ApiError:
        raise
    except Exception:
        reader = PdfReader(io.BytesIO(content), strict=False)
        for page in reader.pages:
            try:
                chunks.append(page.extract_text() or "")
            except Exception:
                continue
    return "\n".join(chunks)


def extract_pdf_layout_and_tables(content: bytes) -> tuple[list[str], list[list[list[str]]], int]:
    """Return (lines, tables, page_count) using pdfplumber in memory."""
    validate_pdf_bytes(content)
    lines: list[str] = []
    tables: list[list[list[str]]] = []
    page_count = 0
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            txt = page.extract_text(layout=True) or page.extract_text() or ""
            for ln in txt.splitlines():
                if ln.strip():
                    lines.append(ln.rstrip())
            for tbl in page.extract_tables() or []:
                cleaned_tbl: list[list[str]] = []
                for row in tbl:
                    if not row:
                        continue
                    cleaned_row = [_normalize_cell_label(str(cell or "")) for cell in row]
                    if any(cleaned_row):
                        cleaned_tbl.append(cleaned_row)
                if cleaned_tbl:
                    tables.append(cleaned_tbl)
    return lines, tables, page_count


def _match_money(text: str, patterns: list[str]) -> int | None:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                return _money_to_minor(m.group(1))
            except Exception:
                continue
    return None


_PAYSTUB_ROW_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    ("ytd_gross_minor", "Gross Pay", (r"\bgross\s*pay\b", r"\bytd\s*gross\b", r"\bgross\s*earnings\b", r"\btotal\s*gross\b", r"\bwages,\s*tips\b")),
    ("ytd_fed_withheld_minor", "Federal Withholding", (r"\bfed(?:eral)?\s*(?:income\s*)?(?:tax|withholding|wh)\b", r"\bfit\b")),
    ("ytd_ca_withheld_minor", "CA State Tax", (r"\bca\s*(?:state\s*)?(?:income\s*)?(?:tax|withholding|wh)\b", r"\bcalifornia\s*(?:income\s*)?(?:tax|withholding)\b", r"\bstate\s*tax\s*-?\s*ca\b")),
    ("ytd_pretax_401k_minor", "Pre-Tax 401(k)", (r"401\s*\(?k\)?", r"\b401k\s*pre-?tax\b")),
    ("ytd_pretax_hsa_minor", "Pre-Tax HSA", (r"\bhsa\b", r"\bhealth\s*savings\b")),
    ("ytd_529_minor", "529 Plan", (r"\b529\b",)),
]


def _extract_ytd_from_row(raw_row: str) -> int | None:
    """In a Workday/ADP/Gusto row like 'Gross Pay   10,208.33   245,000.00', pick the rightmost YTD amount."""
    cleaned = _LONG_DECIMAL_HOURS_RE.sub(" ", raw_row)
    matches = _MONEY_RE.findall(cleaned)
    if not matches or len(matches) > 2:
        return None
    try:
        return _money_to_minor(matches[-1])
    except Exception:
        return None


def _detect_table_section(tbl: list[list[str]]) -> str | None:
    header_text = " ".join(" ".join(r) for r in tbl[:2]).lower()
    if "pay summary" in header_text or ("gross" in header_text and "net pay" in header_text):
        return None
    if "earnings" in header_text:
        return "earnings"
    if "deductions" in header_text:
        return "deductions"
    if "taxes" in header_text:
        return "taxes"
    if not tbl:
        return None
    row0_text = " ".join(c for c in tbl[0] if c).lower()
    if "hours" in row0_text and "amount" in row0_text:
        return "earnings"
    if "employee" in row0_text and "employer" in row0_text:
        return "deductions"
    if "type" in row0_text and "amount" in row0_text:
        body_text = " ".join(" ".join(c for c in r if c) for r in tbl[1:]).lower()
        if "premium ot" in body_text or "qualified tips" in body_text:
            return None
        if any(k in body_text for k in ("federal", "medicare", "social security", "state income tax", "voluntary plan")):
            return "taxes"
        if any(k in body_text for k in ("regular pay", "annual bonus", "stock unit")):
            return "earnings"
        if any(k in body_text for k in ("401k", "hsa", "medical", "dental", "class c offset")):
            return "deductions"
    full_body = " ".join(" ".join(c for c in r if c) for r in tbl).lower()
    if "premium ot" in full_body or "qualified tips" in full_body:
        return None
    if any(k in full_body for k in ("401k", "dental", "vision", "legalaccess", "ltd purpose", "class c")):
        return "deductions"
    if any(k in full_body for k in ("regular pay", "annual bonus", "leave with pay", "goog stock", "spot bonus", "peer bonus")):
        return "earnings"
    if any(k in full_body for k in ("federal", "medicare", "social", "voluntary plan", "ca state")):
        return "taxes"
    return None


def _categorize_earning(label: str) -> str:
    low = label.lower()
    if any(k in low for k in ("regular", "leave with pay", "base pay", "salary", "holiday", "personal time", "pto")):
        return "regular"
    if any(k in low for k in ("bonus", "tip")):
        return "bonus"
    if any(k in low for k in ("goog stock unit", "stock unit", "gsu", "rsu")):
        return "rsu"
    if "hsa er seed" in low:
        return "hsa_er_seed"
    if any(k in low for k in ("group term life", "backup care", "internetstipend", "internet stipend", "imputed")):
        return "imputed"
    return "other"


def _categorize_deduction(label: str) -> str:
    low = label.lower()
    if any(k in low for k in ("401k er match", "er match", "employer match")):
        return "401k_er_match"
    if "401k" in low or "401(k)" in low:
        if "after" in low:
            return "401k_aftertax"
        return "401k_pretax"
    if "after tax" in low or "after-tax" in low:
        return "401k_aftertax"
    if "hsa" in low:
        if "er" in low:
            return "hsa_er"
        return "hsa_ee"
    if any(k in low for k in ("medical", "dental", "vision", "fsa")):
        return "health_fsa"
    if "class c offset" in low or "rsu offset" in low or "stock offset" in low:
        return "rsu_offset"
    return "post_tax"


def _categorize_tax(label: str) -> str:
    low = label.lower()
    if "federal" in low:
        return "federal"
    if "ca state" in low or "california" in low:
        return "ca_state"
    if "medicare" in low:
        return "medicare"
    if "social security" in low:
        return "social_security"
    if any(k in low for k in ("voluntary plan", "vpdi", "sdi", "ca disability", "disability employee")):
        return "ca_vpdi"
    return "other"


def _extract_pay_summary_ytd_gross(tables: list[list[list[str]]], lines: list[str]) -> int | None:
    """Extract authoritative YTD Gross from a Workday/UltiPro 'Pay Summary' table or text block."""
    for tbl in tables:
        header_text = " ".join(" ".join(r) for r in tbl[:2]).lower()
        if "pay summary" in header_text or ("gross" in header_text and ("net pay" in header_text or "fit taxable" in header_text)):
            for row in tbl:
                joined = " ".join(c for c in row if c).strip()
                if not joined:
                    continue
                low_j = joined.lower()
                if low_j.startswith("ytd") or low_j.startswith("year to date"):
                    cleaned = _LONG_DECIMAL_HOURS_RE.sub(" ", joined)
                    money_matches = _MONEY_RE.findall(cleaned)
                    if money_matches:
                        val = _money_to_minor(money_matches[0])
                        if val > 0:
                            return val

    in_summary = False
    remaining = 0
    for raw_line in lines:
        ln = _normalize_cell_label(raw_line)
        low = ln.lower()
        if "pay summary" in low or ("gross" in low and ("net pay" in low or "fit taxable" in low)):
            in_summary = True
            remaining = 6
            continue
        if in_summary:
            remaining -= 1
            if low.startswith("ytd") or low.startswith("year to date"):
                cleaned = _LONG_DECIMAL_HOURS_RE.sub(" ", ln)
                money_matches = _MONEY_RE.findall(cleaned)
                if money_matches:
                    val = _money_to_minor(money_matches[0])
                    if val > 0:
                        return val
            if remaining <= 0:
                in_summary = False
    return None


def _parse_ukg_tables(tables: list[list[list[str]]]) -> dict[str, Any] | None:
    """Parse section-scoped Earnings / Deductions / Taxes tables from Google UKG or similar multi-column PDFs."""
    earnings_items: list[dict[str, Any]] = []
    deduction_items: list[dict[str, Any]] = []
    tax_items: list[dict[str, Any]] = []

    totals: dict[str, Any] = {
        "total_hours_decimal": None,
        "ytd_gross_minor": 0,
        "ytd_regular_minor": 0,
        "ytd_bonus_minor": 0,
        "ytd_rsu_minor": 0,
        "ytd_hsa_er_seed_minor": 0,
        "ytd_imputed_minor": 0,
        "ytd_pretax_401k_minor": 0,
        "ytd_employer_401k_match_minor": 0,
        "ytd_aftertax_401k_minor": 0,
        "ytd_pretax_hsa_minor": 0,
        "ytd_pretax_health_fsa_minor": 0,
        "ytd_rsu_offset_minor": 0,
        "ytd_fed_withheld_minor": 0,
        "ytd_ca_withheld_minor": 0,
        "ytd_medicare_withheld_minor": 0,
        "ytd_ss_withheld_minor": 0,
        "ytd_ca_vpdi_withheld_minor": 0,
    }

    found_sections = 0
    for tbl in tables:
        section = _detect_table_section(tbl)
        if not section:
            continue
        found_sections += 1
        tbl_header_text = " ".join(" ".join(r) for r in tbl[:2]).lower()
        is_4col_deductions = (
            section == "deductions"
            and "current" in tbl_header_text
            and "ytd" in tbl_header_text
            and "employer" in tbl_header_text
        )

        for row in tbl:
            cells = [c.strip() for c in row if c and c.strip()]
            if not cells:
                continue
            hours_str: str | None = None
            if len(cells) == 1:
                raw_cell = cells[0]
                hours_m = _LONG_DECIMAL_HOURS_RE.search(raw_cell)
                hours_str = hours_m.group(0).replace(",", "") if hours_m else None
                cell_no_hours = _LONG_DECIMAL_HOURS_RE.sub(" ", raw_cell)
                money_cells = _MONEY_RE.findall(cell_no_hours)
                if not money_cells:
                    continue
                stripped = _MONEY_RE.sub(" ", cell_no_hours)
                stripped = re.sub(r"-\s+", "-", stripped)
                label = _normalize_cell_label(stripped)
            else:
                label = _normalize_cell_label(cells[0])
                money_cells = [
                    c for c in cells[1:] if _MONEY_RE.fullmatch(c) and not _LONG_DECIMAL_HOURS_RE.fullmatch(c)
                ]
                hours_str = (
                    cells[1].replace(",", "")
                    if len(cells) >= 3 and _HOURS_RE.match(cells[1].replace(",", ""))
                    else None
                )

            low_label = label.lower()
            if not low_label or low_label in ("earnings", "deductions", "taxes", "description", "earncode", "code", "type"):
                continue

            if not money_cells:
                continue

            if section == "earnings":
                if "hour" in low_label:
                    if hours_str:
                        totals["total_hours_decimal"] = hours_str
                    continue
                amt = _money_to_minor(money_cells[-1])
                if low_label.startswith("total"):
                    totals["ytd_gross_minor"] = amt
                    if hours_str:
                        totals["total_hours_decimal"] = hours_str
                    continue
                cat = _categorize_earning(label)
                earnings_items.append(
                    {"label": label, "hours_decimal": hours_str, "amount_minor": amt, "category": cat}
                )
                if cat == "regular":
                    totals["ytd_regular_minor"] += amt
                elif cat == "bonus":
                    totals["ytd_bonus_minor"] += amt
                elif cat == "rsu":
                    totals["ytd_rsu_minor"] += amt
                elif cat == "hsa_er_seed":
                    totals["ytd_hsa_er_seed_minor"] += amt
                elif cat == "imputed":
                    totals["ytd_imputed_minor"] += amt

            elif section == "deductions":
                if low_label.startswith("total"):
                    continue
                cat = _categorize_deduction(label)
                if is_4col_deductions and len(row) >= 5:
                    ee_ytd_raw = (row[2] or "").strip()
                    er_ytd_raw = (row[4] or "").strip()
                    ee_minor = _money_to_minor(ee_ytd_raw) if _MONEY_RE.fullmatch(ee_ytd_raw) else 0
                    er_minor = _money_to_minor(er_ytd_raw) if _MONEY_RE.fullmatch(er_ytd_raw) else 0
                elif len(money_cells) >= 4:
                    ee_minor = _money_to_minor(money_cells[1])
                    er_minor = _money_to_minor(money_cells[3])
                elif is_4col_deductions and len(money_cells) == 2:
                    if cat == "401k_er_match":
                        ee_minor = 0
                        er_minor = _money_to_minor(money_cells[1])
                    else:
                        ee_minor = _money_to_minor(money_cells[1])
                        er_minor = 0
                else:
                    ee_minor = _money_to_minor(money_cells[0])
                    er_minor = _money_to_minor(money_cells[1]) if len(money_cells) >= 2 else 0
                deduction_items.append(
                    {"label": label, "employee_minor": ee_minor, "employer_minor": er_minor, "category": cat}
                )
                if cat == "401k_er_match":
                    totals["ytd_employer_401k_match_minor"] += er_minor if er_minor > 0 else ee_minor
                elif cat == "401k_pretax":
                    totals["ytd_pretax_401k_minor"] += ee_minor
                    totals["ytd_employer_401k_match_minor"] += er_minor
                elif cat == "401k_aftertax":
                    totals["ytd_aftertax_401k_minor"] += ee_minor
                elif cat == "hsa_ee":
                    totals["ytd_pretax_hsa_minor"] += ee_minor
                elif cat == "health_fsa":
                    totals["ytd_pretax_health_fsa_minor"] += ee_minor
                elif cat == "rsu_offset":
                    totals["ytd_rsu_offset_minor"] += ee_minor

            elif section == "taxes":
                if low_label.startswith("total"):
                    continue
                amt = _money_to_minor(money_cells[-1])
                cat = _categorize_tax(label)
                tax_items.append({"label": label, "amount_minor": amt, "category": cat})
                if cat == "federal":
                    totals["ytd_fed_withheld_minor"] += amt
                elif cat == "ca_state":
                    totals["ytd_ca_withheld_minor"] += amt
                elif cat == "medicare":
                    totals["ytd_medicare_withheld_minor"] += amt
                elif cat == "social_security":
                    totals["ytd_ss_withheld_minor"] += amt
                elif cat == "ca_vpdi":
                    totals["ytd_ca_vpdi_withheld_minor"] += amt

    if found_sections == 0 or (not earnings_items and not deduction_items and not tax_items):
        return None

    if totals["ytd_gross_minor"] == 0 and earnings_items:
        totals["ytd_gross_minor"] = sum(item["amount_minor"] for item in earnings_items)

    if totals["total_hours_decimal"] is None and earnings_items:
        hr_sum = sum((Decimal(it["hours_decimal"]) for it in earnings_items if it.get("hours_decimal")), Decimal("0"))
        if hr_sum > 0:
            totals["total_hours_decimal"] = f"{hr_sum:.4f}"

    return {
        **totals,
        "breakdown": {
            "earnings_items": earnings_items,
            "deduction_items": deduction_items,
            "tax_items": tax_items,
        },
    }


def _parse_ukg_text_fallback(lines: list[str]) -> dict[str, Any] | None:
    """Fallback text parser for borderless UKG Pay Summary Print Preview PDFs when pdfplumber finds no tables."""
    synthetic_tables: list[list[list[str]]] = []
    current_section: str | None = None
    current_rows: list[list[str]] = []

    def _flush() -> None:
        nonlocal current_section, current_rows
        if current_section and current_rows:
            synthetic_tables.append([[current_section.title()]] + current_rows)
        current_section = None
        current_rows = []

    for raw_line in lines:
        ln = _normalize_cell_label(raw_line)
        low = ln.lower()
        if not ln:
            continue
        if low in ("earnings", "deductions", "taxes"):
            _flush()
            current_section = low
            continue
        if low.startswith("pay summary") or low.startswith("premium ot") or low.startswith("qualified tips"):
            _flush()
            continue
        ln_no_hours = _LONG_DECIMAL_HOURS_RE.sub(" ", ln)
        money_matches = _MONEY_RE.findall(ln_no_hours)
        if not money_matches:
            continue
        first_money_idx = ln_no_hours.find(money_matches[0])
        label_part = ln_no_hours[:first_money_idx].strip()
        # Strip trailing 4-dec / 2-dec hours token from label_part if present in earnings
        label_tokens = label_part.split()
        hours_tok = None
        if label_tokens and _HOURS_RE.match(label_tokens[-1].replace(",", "")):
            hours_tok = label_tokens.pop()
            label_part = " ".join(label_tokens)
        if not label_part:
            continue
        if current_section is None:
            # Infer section if header wasn't on its own line
            if any(k in label_part.lower() for k in ("federal", "medicare", "social security", "state income tax", "voluntary plan")):
                current_section = "taxes"
            elif any(k in label_part.lower() for k in ("401k", "hsa employee", "hsa er", "fsa", "class c offset")):
                current_section = "deductions"
            elif any(k in label_part.lower() for k in ("regular pay", "annual bonus", "stock unit", "hsa er seed")):
                current_section = "earnings"
        row = [label_part] + ([hours_tok] if hours_tok else []) + money_matches
        if current_section:
            current_rows.append(row)

    _flush()
    return _parse_ukg_tables(synthetic_tables) if synthetic_tables else None


def parse_paystub_pdf(content: bytes) -> dict[str, Any]:
    """Parse Google UKG spatial multi-column tables OR Workday/ADP/Gusto tabular/single-line paystub PDFs."""
    lines, tables, _page_count = extract_pdf_layout_and_tables(content)
    full_text = "\n".join(lines)

    extracted: dict[str, Any] = {
        "employer_name": None,
        "pay_date": None,
        "tax_year": None,
        "is_full_year_summary": False,
        "total_hours_decimal": None,
        "annualization_mode": "annualize_regular",
        "ytd_gross_minor": 0,
        "ytd_fed_withheld_minor": 0,
        "ytd_ca_withheld_minor": 0,
        "ytd_pretax_401k_minor": 0,
        "ytd_pretax_hsa_minor": 0,
        "ytd_529_minor": 0,
        "ytd_regular_minor": 0,
        "ytd_bonus_minor": 0,
        "ytd_rsu_minor": 0,
        "ytd_hsa_er_seed_minor": 0,
        "ytd_imputed_minor": 0,
        "ytd_employer_401k_match_minor": 0,
        "ytd_aftertax_401k_minor": 0,
        "ytd_pretax_health_fsa_minor": 0,
        "ytd_rsu_offset_minor": 0,
        "ytd_medicare_withheld_minor": 0,
        "ytd_ss_withheld_minor": 0,
        "ytd_ca_vpdi_withheld_minor": 0,
        "breakdown": {"earnings_items": [], "deduction_items": [], "tax_items": []},
    }
    found_fields: list[str] = []
    matched_lines: list[dict[str, Any]] = []
    matched_keys: set[str] = set()

    # 1. Employer, Tax Year & Pay Date detection
    emp_match = re.search(r"(?:Employer|Company)\s*[:\-]?\s*([A-Z][^\n\r]{1,78})", full_text, re.IGNORECASE)
    if emp_match:
        extracted["employer_name"] = _normalize_cell_label(emp_match.group(1))
        found_fields.append("employer_name")
    else:
        for ln in lines[:8]:
            if re.search(r"\b(LLC|Inc\.?|Corp\.?|Corporation|Google|Alphabet|Meta|Apple|Amazon|Microsoft)\b", ln, re.IGNORECASE):
                extracted["employer_name"] = _normalize_cell_label(ln)[:80]
                found_fields.append("employer_name")
                break

    yr_match = re.search(r"(?:Tax\s*Year|Year)\s*[:\-]?\s*(20\d{2})\b", full_text, re.IGNORECASE)
    if yr_match:
        extracted["tax_year"] = int(yr_match.group(1))
        found_fields.append("tax_year")

    date_match = re.search(
        r"(?:Pay\s*Date|Check\s*Date|Payment\s*Date|Period\s*End(?:ing)?)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})",
        full_text,
        re.IGNORECASE,
    )
    if not date_match:
        date_match = re.search(
            r"(\d{1,2}/\d{1,2}/\d{2,4}),\s*\d{1,2}:\d{2}\s*[AP]M",
            full_text,
            re.IGNORECASE,
        )
    if date_match:
        parsed_dt = _parse_flexible_date(date_match.group(1))
        if parsed_dt:
            extracted["pay_date"] = parsed_dt
            found_fields.append("pay_date")
            if extracted["tax_year"] is None:
                extracted["tax_year"] = int(parsed_dt[:4])

    # 2. Try Google UKG / Workday / UltiPro spatial multi-column tables first (with text fallback for borderless Print Preview)
    pay_summary_ytd_gross = _extract_pay_summary_ytd_gross(tables, lines)
    ukg = _parse_ukg_tables(tables)
    if ukg is None:
        low_full = full_text.lower()
        if "pay summary" in low_full and any(
            k in low_full for k in ("earnings", "deductions", "401k pretax", "goog stock unit")
        ):
            ukg = _parse_ukg_text_fallback(lines)
    if ukg is not None:
        if pay_summary_ytd_gross is not None and pay_summary_ytd_gross > 0:
            ukg["ytd_gross_minor"] = pay_summary_ytd_gross
        for k, v in ukg.items():
            extracted[k] = v
            if isinstance(v, int) and v > 0:
                matched_keys.add(k)
                found_fields.append(k)
                matched_lines.append(
                    {
                        "field": k,
                        "label": k.replace("ytd_", "").replace("_minor", "").replace("_", " ").title(),
                        "raw_line": "(UKG spatial table)",
                        "value_minor": v,
                    }
                )
        hours_val: Decimal | None = None
        if extracted["total_hours_decimal"]:
            try:
                hours_val = Decimal(extracted["total_hours_decimal"])
                extracted["pay_periods_per_year"] = 26
                extracted["periods_elapsed"] = max(1, min(26, round(float(hours_val) / 80.0)))
            except Exception:
                hours_val = None
        pay_month = 0
        if extracted.get("pay_date"):
            try:
                pay_month = int(str(extracted["pay_date"])[5:7])
            except ValueError:
                pay_month = 0
        is_summary = bool(
            (hours_val is not None and hours_val >= Decimal("2040"))
            or pay_month == 12
            or re.search(r"full\s*year", full_text, re.IGNORECASE)
        )
        extracted["is_full_year_summary"] = is_summary
        extracted["annualization_mode"] = "ytd_as_is" if is_summary else "annualize_regular"
        return {
            **extracted,
            "extracted_fields": found_fields,
            "matched_lines": matched_lines,
            "raw_line_count": len(lines),
            "warnings": [],
        }

    # 3. Check explicit single-line YTD regexes (unambiguous on multi-field lines)
    legacy_extracted, legacy_fields = extract_paystub_fields(full_text)
    for key in legacy_fields:
        if key == "employer_name":
            if not extracted["employer_name"]:
                extracted["employer_name"] = legacy_extracted[key]
                found_fields.append("employer_name")
            continue
        if key not in matched_keys:
            extracted[key] = legacy_extracted[key]
            matched_keys.add(key)
            found_fields.append(key)
            matched_lines.append(
                {
                    "field": key,
                    "label": key.replace("ytd_", "").replace("_minor", "").replace("_", " ").title(),
                    "raw_line": "(YTD regex match)",
                    "value_minor": legacy_extracted[key],
                }
            )

    # 4. Check structured pdfplumber table rows & layout lines (Description | Current | YTD)
    candidate_rows: list[str] = []
    for tbl in tables:
        for row in tbl:
            joined = "   ".join(cell for cell in row if cell)
            if joined:
                candidate_rows.append(joined)
    candidate_rows.extend(lines)

    for raw_row in candidate_rows:
        for field_key, label, patterns in _PAYSTUB_ROW_RULES:
            if field_key in matched_keys:
                continue
            if any(re.search(pat, raw_row, re.IGNORECASE) for pat in patterns):
                val = _extract_ytd_from_row(raw_row)
                if val is not None and val >= 0:
                    extracted[field_key] = val
                    matched_keys.add(field_key)
                    found_fields.append(field_key)
                    matched_lines.append(
                        {
                            "field": field_key,
                            "label": label,
                            "raw_line": re.sub(r"\s{2,}", "   ", raw_row.strip())[:160],
                            "value_minor": val,
                        }
                    )

    warnings: list[str] = []
    if not matched_lines:
        warnings.append("No tabular or YTD paystub rows matched automatically; please verify values.")

    return {
        **extracted,
        "extracted_fields": found_fields,
        "matched_lines": matched_lines,
        "raw_line_count": len(lines),
        "warnings": warnings,
    }


def extract_paystub_fields(text: str) -> tuple[dict[str, Any], list[str]]:
    """Extract YTD paystub/W-2 fields using ADP/Gusto/Workday/W-2 regex heuristics."""
    extracted: dict[str, Any] = {}
    found_fields: list[str] = []

    field_patterns: list[tuple[str, list[str]]] = [
        ("ytd_gross_minor", [r"(?:YTD[ \t]*Gross(?:[ \t]*Pay)?|Gross[ \t]*Earnings[ \t]*YTD|Wages,[ \t]*tips)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
        ("ytd_fed_withheld_minor", [r"(?:YTD[ \t]*Fed(?:eral)?[ \t]*(?:Income[ \t]*)?Tax|Federal[ \t]*Income[ \t]*Tax[ \t]*Withheld)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
        ("ytd_ca_withheld_minor", [r"(?:YTD[ \t]*CA[ \t]*(?:State[ \t]*)?(?:Income[ \t]*)?Tax|California[ \t]*Income[ \t]*Tax)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
        ("ytd_pretax_401k_minor", [r"(?:YTD[ \t]*401[ \t]*\(?k\)?|401k[ \t]*Pre-?Tax[ \t]*YTD)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
        ("ytd_pretax_hsa_minor", [r"(?:YTD[ \t]*HSA|HSA[ \t]*Pre-?Tax[ \t]*YTD)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
        ("ytd_529_minor", [r"(?:YTD[ \t]*529|529[ \t]*Contribution[ \t]*YTD)[ \t]*[:$]?[ \t]*\$?([\d,]+\.\d{2})"]),
    ]

    for key, pats in field_patterns:
        val = _match_money(text, pats)
        if val is not None:
            extracted[key] = val
            found_fields.append(key)

    emp = re.search(r"Employer\s*[:]\s*([^\n\r]{2,80})", text, re.IGNORECASE)
    if emp:
        extracted["employer_name"] = emp.group(1).strip()
        found_fields.append("employer_name")

    return extracted, found_fields


def extract_statement_fields(text: str) -> tuple[dict[str, Any], list[str]]:
    """Extract beginning/ending value, contributions, and dividends from brokerage PDF text."""
    extracted: dict[str, Any] = {}
    found_fields: list[str] = []

    field_patterns: list[tuple[str, list[str]]] = [
        (
            "beginning_value_minor",
            [r"(?:Beginning\s*(?:Account\s*)?Value|Opening\s*Balance|Beginning\s*Balance|Previous\s*(?:Account\s*)?Value|Prior\s*Period\s*Value|Starting\s*Value)\s*[:$]?\s*\$?([\d,]+\.\d{2})"],
        ),
        (
            "ending_value_minor",
            [r"(?:Ending\s*(?:Account\s*|Market\s*)?Value|Quarter\s*Ending\s*Value|Closing\s*Balance|Ending\s*Balance|Total\s*(?:Account\s*|Portfolio\s*|Market\s*)?Value|Net\s*Account\s*Value|Current\s*Value|Portfolio\s*Balance|Total\s*Investments|Total\s*Assets|Account\s*Total)\s*[:$]?\s*\$?([\d,]+\.\d{2})"],
        ),
        (
            "net_contributions_minor",
            [r"(?:Net\s*Contributions|Additions\s*/\s*Subtractions|Net\s*Deposits|Deposits\s*(?:&|and)\s*Withdrawals|Net\s*Cash\s*Flow|Contributions)\s*[:$]?\s*\$?(-?[\d,]+\.\d{2})"],
        ),
        (
            "dividends_minor",
            [r"(?:Dividends(?:\s*(?:&|and)\s*Interest)?|Total\s*Dividends|Interest\s*(?:&|and)\s*Dividends|Total\s*Income)\s*[:$]?\s*\$?([\d,]+\.\d{2})"],
        ),
    ]

    for key, pats in field_patterns:
        val = _match_money(text, pats)
        if val is not None:
            extracted[key] = val
            found_fields.append(key)

    dt_m = re.search(
        r"(?:Statement\s*Date|Period\s*Ending|As\s*of|Through)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if dt_m:
        parsed_dt = _parse_flexible_date(dt_m.group(1))
        if parsed_dt:
            extracted["period_end"] = parsed_dt
            found_fields.append("period_end")

    return extracted, found_fields
