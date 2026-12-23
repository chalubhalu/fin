"""Local-only multi-form Tax Packet parser, sub-document splitter & citation generator (v2.27.0)."""

from __future__ import annotations

import io
import re
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

import pdfplumber
from pypdf import PdfReader

TAX_PACKET_PARSER_VERSION = 7

_LINE_REF_GUARD = r"(?<!from\s)(?<!on\s)(?<!if\s)(?<!than\s)(?<!of\s)(?<!to\s)(?<!enter\s)"

_MONEY_RE = re.compile(r"\(?\$?\s*-?[\d,]+\.\d{2}\)?")
_TAX_MONEY_REGEX = (
    r"(?:\$\s*-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?|-?(?:\d{1,3}(?:,\d{3})+)(?:\.\d{2})?|-?\d+\.\d{2}|(?<!line\s)(?<!lines\s)-?\d{3,}\.(?=\s*$))"
)
_PAGE_SPLIT_RE = re.compile(r"(?:^|\n)\s*\[Page\s+\d+\]\s*(?:\n|$)", re.IGNORECASE)


def _money_to_minor(raw: str) -> int:
    cleaned = raw.replace("$", "").replace(",", "").replace(" ", "").strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    dec = Decimal(cleaned)
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _bps(num_minor: int, den_minor: int) -> int:
    if den_minor <= 0 or num_minor <= 0:
        return 0
    return int((Decimal(num_minor) * Decimal("10000") / Decimal(den_minor)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _safe_excerpt(text: str, limit: int = 320) -> str:
    norm = re.sub(r"\s+", " ", text or "").strip()
    if len(norm) <= limit:
        return norm
    return norm[: limit - 3] + "..."


def _slugify(val: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-")
    return s[:48] or "subdoc"


def extract_pdf_pages_text(content_bytes: bytes | None, fallback_text: str) -> list[str]:
    """Extract per-page text from PDF bytes via pdfplumber/pypdf, or split fallback text cleanly."""
    if content_bytes and content_bytes.startswith(b"%PDF-"):
        pages: list[str] = []
        try:
            with pdfplumber.open(io.BytesIO(content_bytes)) as pdf:
                for page in pdf.pages:
                    txt = page.extract_text(layout=True) or page.extract_text() or ""
                    pages.append(txt)
            if any(p.strip() for p in pages):
                return pages
        except Exception:
            pages = []
        try:
            reader = PdfReader(io.BytesIO(content_bytes), strict=False)
            pages = [page.extract_text() or "" for page in reader.pages]
            if any(p.strip() for p in pages):
                return pages
        except Exception:
            pass

    fb = fallback_text or ""
    if not fb.strip():
        return []
    if "\f" in fb:
        parts = [p for p in fb.split("\f") if p.strip()]
        if parts:
            return parts
    if _PAGE_SPLIT_RE.search(fb):
        parts = [p for p in _PAGE_SPLIT_RE.split(fb) if p.strip()]
        if parts:
            return parts
    return [fb]


_ISSUER_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bcharles\s+schwab\b|\bschwab\b", re.IGNORECASE), "Charles Schwab"),
    (re.compile(r"\bfidelity\b", re.IGNORECASE), "Fidelity"),
    (re.compile(r"\bvanguard\b", re.IGNORECASE), "Vanguard"),
    (re.compile(r"\bmorgan\s+stanley\b|\be\*trade\b|\betrade\b", re.IGNORECASE), "Morgan Stanley / E*TRADE"),
    (re.compile(r"\bmerrill\b", re.IGNORECASE), "Merrill Lynch"),
    (re.compile(r"\bchase\b|\bjpmorgan\b", re.IGNORECASE), "Chase"),
    (re.compile(r"\bbank\s+of\s+america\b", re.IGNORECASE), "Bank of America"),
    (re.compile(r"\bwells\s+fargo\b", re.IGNORECASE), "Wells Fargo"),
    (re.compile(r"\bcoinbase\b", re.IGNORECASE), "Coinbase"),
    (re.compile(r"\bmy529\b", re.IGNORECASE), "my529"),
]


def _detect_issuer(page_text: str) -> str:
    head = page_text[:1500]
    for pat, name in _ISSUER_PATTERNS:
        if pat.search(head):
            return name
    m = re.search(
        r"(?:employer(?:'s)?\s+name|payer(?:'s)?\s+name|lender(?:'s)?\s+name|recipient(?:'s)?\s+name)\s*[:\-]\s*([^\n]{2,60})",
        head,
        re.IGNORECASE,
    )
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip(" :,-")
    return ""


# Ordered from most specific to most general so e.g. "Schedule A (Form 1040)" matches Schedule A, not Form 1040.
_FORM_RULES: list[tuple[str, str, str, tuple[str, ...]]] = [
    # California forms
    ("CA Schedule CA (540)", "state_return", "California Adjustments — Schedule CA (540)", ("schedule ca (540)", "california adjustments")),
    ("CA Schedule D (540)", "state_return", "California Capital Gain or Loss — Schedule D (540)", ("schedule d (540)", "california capital gain")),
    ("CA Schedule P (540)", "state_return", "California Alternative Minimum Tax — Schedule P (540)", ("schedule p (540)",)),
    ("CA Form 5805", "state_return", "California Underpayment of Estimated Tax — Form 5805", ("form 5805", "ca 5805")),
    ("CA Form 540", "state_return", "California Resident Income Tax Return — Form 540", ("ca form 540", "california resident income tax return", "form 540")),
    # Federal schedules & supporting forms (before Form 1040)
    ("Schedule 1", "federal_return", "Schedule 1 — Additional Income & Adjustments", ("schedule 1 (form 1040)", "additional income and adjustments to income")),
    ("Schedule 2", "federal_return", "Schedule 2 — Additional Taxes", ("schedule 2 (form 1040)", "additional taxes")),
    ("Schedule 3", "federal_return", "Schedule 3 — Additional Credits & Payments", ("schedule 3 (form 1040)", "additional credits and payments")),
    ("Schedule A", "deductions_credits", "Schedule A — Itemized Deductions", ("schedule a (form 1040)", "itemized deductions")),
    ("Schedule B", "federal_return", "Schedule B — Interest & Ordinary Dividends", ("schedule b (form 1040)", "interest and ordinary dividends")),
    ("Schedule C", "federal_return", "Schedule C — Profit or Loss From Business", ("schedule c (form 1040)", "profit or loss from business")),
    ("Schedule D", "federal_return", "Schedule D — Capital Gains & Losses", ("schedule d (form 1040)", "capital gains and losses")),
    ("Schedule E", "federal_return", "Schedule E — Supplemental Income & Loss", ("schedule e (form 1040)", "supplemental income and loss")),
    ("Form 8949", "federal_return", "Form 8949 — Sales & Dispositions of Capital Assets", ("form 8949", "sales and other dispositions of capital assets")),
    ("Form 8889", "federal_return", "Form 8889 — Health Savings Accounts (HSAs)", ("form 8889", "health savings accounts")),
    ("Form 6251", "federal_return", "Form 6251 — Alternative Minimum Tax", ("form 6251", "alternative minimum tax")),
    ("Form 8959", "federal_return", "Form 8959 — Additional Medicare Tax", ("form 8959", "additional medicare tax")),
    ("Form 8960", "federal_return", "Form 8960 — Net Investment Income Tax", ("form 8960", "net investment income tax")),
    ("Form 1116", "federal_return", "Form 1116 — Foreign Tax Credit", ("form 1116", "foreign tax credit")),
    ("Form 8606", "federal_return", "Form 8606 — Nondeductible IRAs", ("form 8606", "nondeductible iras")),
    ("Form 8812", "federal_return", "Form 8812 — Credits for Qualifying Children", ("form 8812", "credits for qualifying children")),
    ("Form 2441", "federal_return", "Form 2441 — Child & Dependent Care Expenses", ("form 2441", "child and dependent care expenses")),
    ("Form 1040", "federal_return", "Form 1040 — U.S. Individual Income Tax Return", ("form 1040", "u.s. individual income tax return")),
    # Peripheral income / portfolio / deduction forms
    ("Consolidated 1099", "portfolio_tax", "Consolidated 1099 Tax Statement", ("consolidated 1099", "composite 1099")),
    ("Form W-2", "income_forms", "Form W-2 — Wage and Tax Statement", ("form w-2", "wage and tax statement")),
    ("Form 1099-DIV", "portfolio_tax", "Form 1099-DIV — Dividends and Distributions", ("form 1099-div", "dividends and distributions")),
    ("Form 1099-INT", "portfolio_tax", "Form 1099-INT — Interest Income", ("form 1099-int", "1099-int")),
    ("Form 1099-B", "portfolio_tax", "Form 1099-B — Proceeds From Broker Transactions", ("form 1099-b", "proceeds from broker")),
    ("Form 1099-R", "income_forms", "Form 1099-R — Distributions From Pensions / Retirement", ("form 1099-r", "distributions from pensions")),
    ("Form 1099-NEC", "income_forms", "Form 1099-NEC — Nonemployee Compensation", ("form 1099-nec", "nonemployee compensation")),
    ("Form 1099-MISC", "income_forms", "Form 1099-MISC — Miscellaneous Information", ("form 1099-misc",)),
    ("Form 1099-Q", "portfolio_tax", "Form 1099-Q — Qualified Education Program Payments", ("form 1099-q",)),
    ("Form 1099-SA", "portfolio_tax", "Form 1099-SA — Distributions From an HSA", ("form 1099-sa",)),
    ("Form 1098-T", "deductions_credits", "Form 1098-T — Tuition Statement", ("form 1098-t", "tuition statement")),
    ("Form 1098", "deductions_credits", "Form 1098 — Mortgage Interest Statement", ("form 1098", "mortgage interest statement")),
    ("Form 5498-SA", "portfolio_tax", "Form 5498-SA — HSA / MSA Contribution Information", ("form 5498-sa",)),
    ("Form 5498", "portfolio_tax", "Form 5498 — IRA Contribution Information", ("form 5498",)),
    ("Schedule K-1", "income_forms", "Schedule K-1 — Partner / Shareholder Income", ("schedule k-1",)),
    ("Form 1095-A", "deductions_credits", "Form 1095-A — Health Insurance Marketplace", ("form 1095-a",)),
    ("Form 1095-C", "deductions_credits", "Form 1095-C — Employer-Provided Health Insurance", ("form 1095-c",)),
    (
        "Equity / RSU Supplemental Tax Statement",
        "portfolio_tax",
        "Equity / RSU Supplemental Tax Statement",
        ("rsu supplemental", "equity supplemental", "stock plan supplemental", "espp tax statement"),
    ),
]


_COVER_SUMMARY_MARKERS: tuple[str, ...] = (
    "filing instructions",
    "tax return summary",
    "return summary",
    "summary of tax return",
    "two-year comparison",
    "client copy",
    "transmittal letter",
    "federal and state summary",
    "filing summary",
)

_OFFICIAL_FORM_HEADERS: tuple[str, ...] = (
    "department of the treasury",
    "internal revenue service",
    "omb no. 1545-0074",
    "california resident income tax return",
    "franchise tax board",
    "540 side 1",
    "540 side 2",
)


def _classify_page_form(page_text: str) -> dict[str, str]:
    low = re.sub(r"\s+", " ", (page_text or "").lower()).strip()
    head = low[:650]
    tail = low[-500:]
    top250 = low[:250]
    issuer = _detect_issuer(page_text)
    if any(m in head for m in _COVER_SUMMARY_MARKERS) and not any(h in head for h in _OFFICIAL_FORM_HEADERS):
        return {
            "form_type": "Tax Return Summary",
            "category_group": "summary",
            "title": "Tax Return Summary",
            "issuer": issuer,
        }
    # Official CA Form 540 Side 1–5 often prints "Form 540 2025 Side 2" in the footer while mentioning
    # "Attach Schedule P (540)" / "Schedule CA (540)" inline. Detect explicit CA 540 side markers BEFORE schedules.
    is_ca_schedule_header = bool(
        re.search(
            r"(?<!attach\s)(?<!see\s)(?<!from\s)(?<!complete\s)(?<!use\s)\b(?:schedule\s+(?:ca|d|p)\s*\(540\)|form\s*5805)\b",
            top250,
        )
    )
    if not is_ca_schedule_header:
        if re.search(
            r"\b(?:form\s*)?540\b[^\n]{0,30}\bside\s*[1-5]\b|\bside\s*[1-5]\b[^\n]{0,30}\b(?:form\s*)?540\b|california\s+resident\s+income\s+tax\s+return",
            f"{head} {tail}",
        ):
            return {
                "form_type": "CA Form 540",
                "category_group": "state_return",
                "title": "California Resident Income Tax Return — Form 540",
                "issuer": issuer,
            }
    has_1040_in_head = "form 1040" in head
    has_authentic_540_in_head = "california resident income tax return" in head or "540 side" in head
    for region in (head, low):
        best: tuple[int, int, str, str, str] | None = None
        for rule_idx, (form_type, cat_group, title, needles) in enumerate(_FORM_RULES):
            if form_type == "CA Form 540" and has_1040_in_head and not has_authentic_540_in_head:
                continue
            positions = [region.find(n) for n in needles]
            found = [p for p in positions if p != -1]
            if found:
                cand = (min(found), rule_idx, form_type, cat_group, title)
                if best is None or (cand[0], cand[1]) < (best[0], best[1]):
                    best = cand
        if best is not None:
            return {
                "form_type": best[2],
                "category_group": best[3],
                "title": best[4],
                "issuer": issuer,
            }
    return {
        "form_type": "Tax Return Summary",
        "category_group": "summary",
        "title": "Tax Return Summary",
        "issuer": issuer,
    }


def _extract_rightmost_valid_money(segment: str) -> int:
    """Return rightmost valid money token in `segment` (ignoring bare 4-digit years like 2025)."""
    matches = list(re.finditer(_TAX_MONEY_REGEX, segment))
    for m in reversed(matches):
        raw = (m.group(0) or "").strip()
        if not raw.startswith("$") and "." not in raw and "," not in raw:
            continue
        try:
            val = _money_to_minor(raw)
            if val != 0:
                return val
        except Exception:
            continue
    return 0


def _extract_tax_line_money(text: str, prefixes: list[str]) -> int:
    """Extract rightmost valid money token on matched line (up to 280 chars), falling back to continuation line."""
    for prefix in prefixes:
        pat = rf"(?:{prefix})([^\n]{{0,280}})"
        for m in re.finditer(pat, text, re.IGNORECASE):
            same_line_tail = m.group(1) or ""
            val = _extract_rightmost_valid_money(same_line_tail)
            if val != 0:
                return val
            # Fallback to immediately following continuation line if not a new numbered form line
            rest = text[m.end() :]
            if rest.startswith("\n"):
                next_line = rest[1:].split("\n", 1)[0][:280]
                is_refund_prefix = bool(re.search(r"overpaid|refund", prefix, re.IGNORECASE))
                if (
                    next_line.strip()
                    and not re.match(r"^\s*(?:line\s*\d+|[●■•]?\s*\d{1,3}[a-z]?\s+[A-Za-z])", next_line, re.IGNORECASE)
                    and not (is_refund_prefix and re.search(r"amount\s+you\s+owe|tax\s+due", next_line, re.IGNORECASE))
                ):
                    val2 = _extract_rightmost_valid_money(next_line)
                    if val2 != 0:
                        return val2
    return 0


def _extract_first_money(text: str, patterns: list[str]) -> int:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            try:
                return _money_to_minor(m.group(1))
            except Exception:
                continue
    return 0


def _extract_subdoc_metrics(form_type: str, text: str) -> dict[str, Any]:
    metrics: dict[str, Any] = {}
    if form_type == "Form 1040":
        for k, prefixes in (
            ("wages_minor", [r"\b1z\s+(?:add\s+lines|total\s+wages|wages)", rf"{_LINE_REF_GUARD}\bline\s*1z\b", r"\b1a\s+total\s+amount\s+from\s+form", r"\b1[az]\s+wages", rf"{_LINE_REF_GUARD}\bline\s*1a\b", r"wages,\s*salaries,\s*tips", r"total\s+wages"]),
            ("agi_minor", [r"this\s+is\s+your\s+adjusted\s+gross\s+income", r"\b11a?\s+subtract\s+line\s*10\s+from\s+line\s*9", r"\b11a?\s+adjusted\s+gross\s+income", rf"{_LINE_REF_GUARD}\bline\s*11a?\b", r"adjusted\s+gross\s+income", r"\bfed(?:eral)?\s+agi\b"]),
            ("deduction_minor", [r"\b12e?\s+(?:standard|itemized)\s+deduction", r"standard\s+deduction\s+or\s+itemized", rf"{_LINE_REF_GUARD}\bline\s*12e?\b"]),
            ("taxable_income_minor", [r"this\s+is\s+your\s+taxable\s+income", r"\b15\s+(?:subtract\s+line\s*14\s+from\s+line\s*11a?|taxable\s+income)", rf"{_LINE_REF_GUARD}\bline\s*15\b", r"(?:federal\s+)?taxable\s+income"]),
            ("total_tax_minor", [r"this\s+is\s+your\s+total\s+tax", r"\b24\s+(?:add\s+lines\s*22\s+and\s+23|total\s+tax)", rf"{_LINE_REF_GUARD}\bline\s*24\b", r"total\s+tax", r"form\s*1040[^\n]{0,30}total\s*tax"]),
            ("withheld_minor", [r"\b25d\s+(?:add\s+lines\s*25a|federal\s+income\s+tax\s+withheld)", rf"{_LINE_REF_GUARD}\bline\s*25d\b", r"\b25a\s+federal\s+income\s+tax\s+withheld", rf"{_LINE_REF_GUARD}\bline\s*25a\b", r"federal\s+income\s+tax\s+withheld", r"total\s+withheld"]),
            ("estimated_paid_minor", [r"\b26\s+202[0-9]\s+estimated", rf"{_LINE_REF_GUARD}\bline\s*26\b", r"estimated\s+tax\s+payments"]),
            ("refund_minor", [r"\b3[45]a?\s+(?:if\s+line\s*33\s+is\s+more|amount\s+you\s+overpaid|overpaid|amount\s+you\s+want\s+refunded)", r"amount\s+you\s+want\s+refunded", r"amount\s+you\s+overpaid", rf"{_LINE_REF_GUARD}\bline\s*3[45]a?\b", r"overpaid", r"federal\s+refund"]),
            ("owed_minor", [r"\b37\s+(?:subtract\s+line\s*33|amount\s+you\s+owe)", r"amount\s+you\s+owe", rf"{_LINE_REF_GUARD}\bline\s*37\b", r"federal\s+tax\s+owed"]),
        ):
            v = _extract_tax_line_money(text, prefixes)
            if v:
                metrics[k] = v
    elif form_type == "CA Form 540":
        for k, prefixes in (
            ("ca_agi_minor", [r"\b17\s+(?:california|ca)\s+adjusted\s+gross\s+income", r"combine\s+line\s*13\s+and\s+line\s*16", r"california\s+adjusted\s+gross\s+income", r"[●■•]\s*17\b", rf"{_LINE_REF_GUARD}\bline\s*17\b", r"ca\s+adjusted\s+gross\s+income", r"california\s+agi"]),
            ("ca_taxable_income_minor", [r"\b19\s+(?:subtract\s+line\s*18\s+from\s+line\s*17|(?:ca\s+|california\s+)?taxable\s+income)", r"subtract\s+line\s*18\s+from\s+line\s*17", r"[●■•]\s*19\b", rf"{_LINE_REF_GUARD}\bline\s*19\b", r"(?:ca\s+|california\s+)?taxable\s+income"]),
            ("ca_line31_tax_minor", [r"(?:^|\n)\s*31\s+tax\b", r"[●■•]\s*31\b"]),
            (
                "ca_total_tax_minor",
                [
                    r"add\s+line\s*48,\s*line\s*61,\s*line\s*62,\s*and\s+line\s*63",
                    r"add\s+line\s*48[^\n]{0,70}line\s*63",
                    r"add\s+lines?\s*48[^\n]{0,45}63",
                    r"this\s+is\s+your\s+total\s+tax",
                    r"(?:^|\n)\s*64\s+(?:add\s+line|total\s+tax)",
                    r"total\s+tax[^\n]{0,40}[●■•]?\s*64\b",
                    r"[●■•]\s*64\b",
                    rf"{_LINE_REF_GUARD}\bline\s*64\b",
                    r"ca\s+total\s+tax",
                    r"california\s+total\s+tax",
                ],
            ),
            ("ca_withheld_minor", [r"\b71\s+(?:california|ca)\s+income\s+tax\s+withheld", r"[●■•]\s*71\b", rf"{_LINE_REF_GUARD}\bline\s*71\b", r"california\s+income\s+tax\s+withheld", r"ca\s+income\s+tax\s+withheld", r"california\s+tax\s+withheld"]),
            ("ca_estimated_paid_minor", [r"\b72\s+estimated\s+tax", rf"{_LINE_REF_GUARD}\bline\s*72\b"]),
            ("ca_refund_minor", [r"if\s+line\s*78\s+is\s+more\s+than\s+line\s*64", r"\b(?:97|99)\s+(?:overpaid\s+tax|overpaid|refund\s+or\s+no\s+amount\s+due|refund)", rf"{_LINE_REF_GUARD}\bline\s*(?:97|99)\b", r"ca\s+refund", r"overpaid\s+tax"]),
            ("ca_owed_minor", [r"if\s+line\s*64\s+is\s+more\s+than\s+line\s*78", r"\b(?:100|111)\s+(?:tax\s+due|amount\s+you\s+owe)", rf"{_LINE_REF_GUARD}\bline\s*(?:100|111)\b", r"ca\s+tax\s+due", r"amount\s+you\s+owe"]),
        ):
            v = _extract_tax_line_money(text, prefixes)
            if v:
                metrics[k] = v
        # Plausibility guard: if ca_total_tax looks like a balance due / refund or <2.5% on $200k+ AGI, prefer plausible Line 31 tax
        c_agi = int(metrics.get("ca_agi_minor") or 0)
        c_tot = int(metrics.get("ca_total_tax_minor") or 0)
        c_l31 = int(metrics.get("ca_line31_tax_minor") or 0)
        c_owed = int(metrics.get("ca_owed_minor") or 0)
        c_ref = int(metrics.get("ca_refund_minor") or 0)
        if c_tot > 0 and c_l31 > 0:
            suspicious_low = c_agi >= 20_000_000 and (c_tot / float(c_agi)) < 0.025
            matches_balance = (c_owed > 0 and c_tot == c_owed) or (c_ref > 0 and c_tot == c_ref)
            l31_plausible = c_agi == 0 or (0.025 < (c_l31 / float(c_agi)) <= 0.15)
            if (suspicious_low or matches_balance) and l31_plausible:
                metrics["ca_total_tax_minor"] = c_l31
    elif form_type == "Schedule A":
        v = _extract_tax_line_money(text, [r"total\s+itemized\s+deductions", r"itemized\s+deductions"])
        if v:
            metrics["itemized_deductions_minor"] = v
    elif form_type == "Schedule D":
        v = _extract_tax_line_money(text, [r"net\s+capital\s+gain(?:\s+or\s+\(?loss\)?)?", r"total\s+capital\s+gain"])
        if v:
            metrics["net_capital_gain_minor"] = v
    elif form_type == "Form W-2":
        w = _extract_tax_line_money(text, [r"box\s*1\b", r"wages,\s*tips,\s*other\s*comp(?:ensation)?"])
        wh = _extract_tax_line_money(text, [r"box\s*2\b", r"federal\s+income\s+tax\s+withheld"])
        k401 = _extract_tax_line_money(text, [r"box\s*12[^\n]{0,30}\bcode\s*d\b", r"\b12[a-d]?\s+d\b", r"\bcode\s*d\b"])
        hsa = _extract_tax_line_money(text, [r"box\s*12[^\n]{0,30}\bcode\s*w\b", r"\b12[a-d]?\s+w\b", r"\bcode\s*w\b"])
        if w:
            metrics["wages_minor"] = w
        if wh:
            metrics["fed_withheld_minor"] = wh
        if k401:
            metrics["w2_pretax_401k_minor"] = k401
        if hsa:
            metrics["w2_pretax_hsa_minor"] = hsa
    elif form_type in ("Form 1099-DIV", "Consolidated 1099"):
        od = _extract_tax_line_money(text, [r"total\s+ordinary\s+dividends", r"ordinary\s+dividends"])
        qd = _extract_tax_line_money(text, [r"qualified\s+dividends"])
        if od:
            metrics["ordinary_dividends_minor"] = od
        if qd:
            metrics["qualified_dividends_minor"] = qd
    elif form_type == "Form 1099-INT":
        ti = _extract_tax_line_money(text, [r"interest\s+income", r"taxable\s+interest"])
        if ti:
            metrics["taxable_interest_minor"] = ti
    elif form_type == "Form 1099-B":
        cg = _extract_tax_line_money(text, [r"net\s+gain(?:\s+or\s+loss)?", r"realized\s+gain"])
        if cg:
            metrics["net_capital_gain_minor"] = cg
    elif form_type == "Form 1098":
        mi = _extract_tax_line_money(text, [r"mortgage\s+interest\s+received", r"box\s*1\b[^\n]*mortgage\s+interest"])
        if mi:
            metrics["mortgage_interest_minor"] = mi
    elif form_type == "Form 8960":
        niit = _extract_tax_line_money(text, [r"net\s+investment\s+income\s+tax", r"\bniit\b"])
        if niit:
            metrics["niit_minor"] = niit
    elif form_type == "Form 1116":
        ftc = _extract_tax_line_money(text, [r"foreign\s+tax\s+credit"])
        if ftc:
            metrics["foreign_tax_credit_minor"] = ftc
    return metrics


def strip_subdoc_full_text(packet: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe copy of the tax packet without raw full_text on sub_documents."""
    out = dict(packet)
    cleaned_subs: list[dict[str, Any]] = []
    for sub in packet.get("sub_documents", []):
        s_copy = {k: v for k, v in sub.items() if k != "full_text"}
        cleaned_subs.append(s_copy)
    out["sub_documents"] = cleaned_subs
    return out


def _resolve_tax_year(
    pages: list[str],
    sub_documents: list[dict[str, Any]],
    document_title: str,
    filename: str,
) -> int:
    """Resolve tax year in strict priority so cover-letter filing dates never override Form 1040/540."""
    # 1) Form 1040 / CA Form 540 sub-doc pages
    form_pages_text = " ".join(
        s.get("full_text", "")[:1200]
        for s in sub_documents
        if s.get("form_type") in ("Form 1040", "CA Form 540")
    )
    if form_pages_text:
        m1 = re.search(
            r"(?:taxable\s+year|tax\s+year|form\s*1040[^\n]{0,40}|form\s*540[^\n]{0,40})\b(202[0-9])\b|\b(202[0-9])\s+(?:form\s*540|form\s*1040|california\s+resident)",
            form_pages_text,
            re.IGNORECASE,
        )
        if m1:
            return int(m1.group(1) or m1.group(2))
        m1b = re.search(r"\b(202[0-9])\b", form_pages_text)
        if m1b:
            return int(m1b.group(1))

    # 2) Year paired with tax/1040/540/return in title or filename
    name_str = f"{document_title} {filename}"
    m2 = re.search(
        r"\b(202[0-9])\b[^\n]{0,30}(?:tax|1040|540|return)|(?:tax|1040|540|return)[^\n]{0,30}\b(202[0-9])\b",
        name_str,
        re.IGNORECASE,
    )
    if m2:
        return int(m2.group(1) or m2.group(2))

    # 3) Explicit Tax Year 202X in first two pages
    first_two = " ".join(pages[:2])[:1500]
    m3 = re.search(r"(?:tax\s*year|taxable\s*year|for\s+(?:the\s+)?year)[^\n\d]{0,16}(202[0-9])\b", first_two, re.IGNORECASE)
    if m3:
        return int(m3.group(1))

    # 4) Any year in title/filename BEFORE generic cover-letter dates
    m4 = re.search(r"\b(202[0-9])\b", name_str)
    if m4:
        return int(m4.group(1))

    m5 = re.search(r"\b(202[0-9])\b", first_two)
    return int(m5.group(1)) if m5 else 2025


def parse_tax_packet(
    filename: str,
    content_bytes: bytes | None,
    extracted_text: str,
    *,
    document_title: str = "",
) -> dict[str, Any]:
    """Parse a multi-form tax return PDF/text into sub-documents, integer-minor actuals & citation insights."""
    pages = extract_pdf_pages_text(content_bytes, extracted_text)
    if not pages and extracted_text.strip():
        pages = [extracted_text]

    raw_groups: list[dict[str, Any]] = []
    for idx, page_txt in enumerate(pages):
        page_num = idx + 1
        info = _classify_page_form(page_txt)
        if (
            raw_groups
            and raw_groups[-1]["form_type"] == info["form_type"]
            and raw_groups[-1]["issuer"] == info["issuer"]
            and raw_groups[-1]["page_end"] == page_num - 1
        ):
            raw_groups[-1]["page_end"] = page_num
            raw_groups[-1]["pages_text"].append(page_txt)
        else:
            raw_groups.append(
                {
                    "form_type": info["form_type"],
                    "category_group": info["category_group"],
                    "title": info["title"],
                    "issuer": info["issuer"],
                    "page_start": page_num,
                    "page_end": page_num,
                    "pages_text": [page_txt],
                }
            )

    sub_documents: list[dict[str, Any]] = []
    for idx, grp in enumerate(raw_groups):
        full_text = "\n\n".join(grp["pages_text"]).strip()
        p_start = grp["page_start"]
        p_end = grp["page_end"]
        citation_label = f"{grp['form_type']} · pp. {p_start}–{p_end}" if p_end > p_start else f"{grp['form_type']} · p. {p_start}"
        sub_id = f"{idx + 1}-{_slugify(grp['form_type'])}"
        metrics = _extract_subdoc_metrics(grp["form_type"], full_text)
        sub_documents.append(
            {
                "sub_doc_id": sub_id,
                "form_type": grp["form_type"],
                "category_group": grp["category_group"],
                "title": grp["title"],
                "issuer": grp["issuer"],
                "page_start": p_start,
                "page_end": p_end,
                "page_count": p_end - p_start + 1,
                "citation_label": citation_label,
                "key_metrics": metrics,
                "excerpt": _safe_excerpt(full_text, 320),
                "full_text": full_text,
            }
        )

    tax_year = _resolve_tax_year(pages, sub_documents, document_title, filename)

    # Aggregate actuals from sub-documents first, then fallback to full packet text
    joined_text = "\n\n".join(pages)
    sub_by_form: dict[str, list[dict[str, Any]]] = {}
    for sub in sub_documents:
        sub_by_form.setdefault(sub["form_type"], []).append(sub)

    def _rank_singleton_subdocs(
        form_type: str,
        *,
        fed_tax_ref: int = 0,
        fed_agi_ref: int = 0,
    ) -> list[dict[str, Any]]:
        subs = list(sub_by_form.get(form_type, []))
        if not subs:
            return []
        if form_type == "CA Form 540":
            valid: list[dict[str, Any]] = []
            for s in subs:
                km = s.get("key_metrics") or {}
                c_tax = int(km.get("ca_total_tax_minor") or 0)
                c_agi = int(km.get("ca_agi_minor") or 0)
                if fed_tax_ref > 0 and c_tax > 0 and c_tax == fed_tax_ref:
                    continue
                denom = c_agi if c_agi > 0 else fed_agi_ref
                if denom > 0 and c_tax > 0 and (c_tax / float(denom)) > 0.15:
                    continue
                valid.append(s)
            subs = valid

            def _ca_implausibly_low(s: dict[str, Any]) -> int:
                km = s.get("key_metrics") or {}
                c_tax = int(km.get("ca_total_tax_minor") or 0)
                c_agi = int(km.get("ca_agi_minor") or 0)
                denom = c_agi if c_agi > 0 else fed_agi_ref
                if denom >= 20_000_000 and c_tax > 0 and (c_tax / float(denom)) < 0.025:
                    return 1
                return 0

            return sorted(
                subs,
                key=lambda s: (
                    _ca_implausibly_low(s),
                    0 if int(s.get("page_count") or 1) > 1 else 1,
                    -sum(1 for v in (s.get("key_metrics") or {}).values() if v),
                    int(s.get("page_start") or 0),
                ),
            )
        return sorted(
            subs,
            key=lambda s: (
                0 if int(s.get("page_count") or 1) > 1 else 1,
                -sum(1 for v in (s.get("key_metrics") or {}).values() if v),
                int(s.get("page_start") or 0),
            ),
        )

    def _pick_primary_subdoc(
        form_type: str,
        *,
        fed_tax_ref: int = 0,
        fed_agi_ref: int = 0,
    ) -> dict[str, Any] | None:
        ranked = _rank_singleton_subdocs(form_type, fed_tax_ref=fed_tax_ref, fed_agi_ref=fed_agi_ref)
        return ranked[0] if ranked else None

    def _from_primary_form(
        form_type: str,
        key: str,
        *,
        fed_tax_ref: int = 0,
        fed_agi_ref: int = 0,
    ) -> int:
        """Pick canonical primary sub-doc for singleton forms (never sum duplicate copies; fill missing 0s only)."""
        ranked = _rank_singleton_subdocs(form_type, fed_tax_ref=fed_tax_ref, fed_agi_ref=fed_agi_ref)
        for s in ranked:
            val = int((s.get("key_metrics") or {}).get(key, 0) or 0)
            if val != 0:
                return val
        return 0

    def _from_additive_forms(forms: tuple[str, ...], key: str) -> int:
        """Sum additive forms (W-2, 1099-*, 1098) after deduplicating identical client/filing copies."""
        total = 0
        seen: set[tuple[Any, ...]] = set()
        for f in forms:
            for s in sub_by_form.get(f, []):
                km = s.get("key_metrics") or {}
                sig = (
                    f,
                    (s.get("issuer") or "").strip().lower(),
                    tuple(sorted((str(k), int(v or 0)) for k, v in km.items())),
                )
                if sig in seen:
                    continue
                seen.add(sig)
                total += int(km.get(key, 0) or 0)
        return total

    fed_wages = _from_primary_form("Form 1040", "wages_minor") or _from_additive_forms(("Form W-2",), "wages_minor") or _extract_tax_line_money(joined_text, [r"wages,\s*salaries,\s*tips", r"total\s+wages"])
    fed_agi = _from_primary_form("Form 1040", "agi_minor") or _extract_tax_line_money(joined_text, [r"adjusted\s+gross\s+income", r"\bfed(?:eral)?\s+agi\b"])
    fed_deduction = _from_primary_form("Form 1040", "deduction_minor") or _from_primary_form("Schedule A", "itemized_deductions_minor") or _extract_tax_line_money(joined_text, [r"standard\s+or\s+itemized\s+deductions", r"itemized\s+deductions", r"standard\s+deduction"])
    fed_taxable = _from_primary_form("Form 1040", "taxable_income_minor") or _extract_tax_line_money(joined_text, [r"(?:federal\s+)?taxable\s+income"])
    fed_total_tax = _from_primary_form("Form 1040", "total_tax_minor") or _extract_tax_line_money(joined_text, [r"total\s+tax", r"prior\s*year\s*fed(?:eral)?\s*tax", r"form\s*1040[^\n]*tax"])
    fed_withheld = _from_primary_form("Form 1040", "withheld_minor") or _from_additive_forms(("Form W-2",), "fed_withheld_minor") or _extract_tax_line_money(joined_text, [r"federal\s+income\s+tax\s+withheld"])
    fed_est_paid = _from_primary_form("Form 1040", "estimated_paid_minor") or _extract_tax_line_money(joined_text, [r"estimated\s+tax\s+payments"])
    has_1040 = bool(sub_by_form.get("Form 1040"))
    def _reconcile_refund_vs_owed(refund: int, owed: int, total_tax: int, total_paid: int) -> tuple[int, int]:
        """Enforce mutual exclusion: a return cannot simultaneously have positive refund and positive amount owed."""
        if refund > 0 and owed > 0:
            if total_tax > 0 and total_paid > 0:
                return (refund, 0) if total_paid >= total_tax else (0, owed)
            return (refund, 0) if refund >= owed else (0, owed)
        return (refund, owed)

    fed_refund = _from_primary_form("Form 1040", "refund_minor") or _extract_tax_line_money(
        joined_text, [r"federal\s+refund"] if has_1040 else [r"federal\s+refund", r"overpaid"]
    )
    fed_owed = _from_primary_form("Form 1040", "owed_minor") or _extract_tax_line_money(
        joined_text, [r"federal\s+tax\s+owed"] if has_1040 else [r"federal\s+tax\s+owed", r"amount\s+you\s+owe"]
    )
    fed_refund, fed_owed = _reconcile_refund_vs_owed(fed_refund, fed_owed, fed_total_tax, fed_withheld + fed_est_paid)

    ca_agi = _from_primary_form("CA Form 540", "ca_agi_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(joined_text, [r"ca\s+adjusted\s+gross\s+income", r"california\s+agi"])
    ca_taxable = _from_primary_form("CA Form 540", "ca_taxable_income_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(joined_text, [r"ca\s+taxable\s+income"])
    ca_total_tax = _from_primary_form("CA Form 540", "ca_total_tax_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(
        joined_text,
        [
            r"add\s+line\s*48,\s*line\s*61,\s*line\s*62[^\n]{0,40}line\s*63",
            r"california\s+total\s+tax",
            r"(?:california|ca\s*540)\s+tax\s+liability",
            r"ca\s*540[^\n]*tax",
            r"ca\s*total\s*tax",
            r"total\s*ca\s*tax",
        ],
    )
    if fed_total_tax > 0 and ca_total_tax == fed_total_tax:
        ca_total_tax = 0
    ca_denom_check = ca_agi if ca_agi > 0 else fed_agi
    if ca_denom_check > 0 and ca_total_tax > 0 and (ca_total_tax / float(ca_denom_check)) > 0.15:
        ca_total_tax = 0
    ca_withheld = _from_primary_form("CA Form 540", "ca_withheld_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(joined_text, [r"ca\s+income\s+tax\s+withheld", r"california\s+tax\s+withheld"])
    ca_est_paid = _from_primary_form("CA Form 540", "ca_estimated_paid_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi)
    ca_refund = _from_primary_form("CA Form 540", "ca_refund_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(joined_text, [r"ca\s+refund"])
    ca_owed = _from_primary_form("CA Form 540", "ca_owed_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi) or _extract_tax_line_money(joined_text, [r"ca\s+tax\s+due"])
    ca_line31 = _from_primary_form("CA Form 540", "ca_line31_tax_minor", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi)
    if ca_total_tax > 0:
        suspicious_low = ca_denom_check >= 20_000_000 and (ca_total_tax / float(ca_denom_check)) < 0.025
        matches_bal = (ca_owed > 0 and ca_total_tax == ca_owed) or (ca_refund > 0 and ca_total_tax == ca_refund)
        if suspicious_low or matches_bal:
            if ca_line31 > 0 and (ca_denom_check == 0 or 0.025 < (ca_line31 / float(ca_denom_check)) <= 0.15):
                ca_total_tax = ca_line31
            else:
                alt_ca = _extract_tax_line_money(
                    joined_text,
                    [r"california\s+total\s+tax", r"ca\s*540[^\n]{0,40}total\s*tax", r"ca\s+total\s+tax"],
                )
                if alt_ca > 0 and alt_ca != fed_total_tax and (ca_denom_check == 0 or 0.025 < (alt_ca / float(ca_denom_check)) <= 0.15):
                    ca_total_tax = alt_ca
    ca_refund, ca_owed = _reconcile_refund_vs_owed(ca_refund, ca_owed, ca_total_tax, ca_withheld + ca_est_paid)

    ord_divs = _from_additive_forms(("Form 1099-DIV", "Consolidated 1099"), "ordinary_dividends_minor") or _extract_tax_line_money(joined_text, [r"ordinary\s+dividends"])
    qual_divs = _from_additive_forms(("Form 1099-DIV", "Consolidated 1099"), "qualified_dividends_minor") or _extract_tax_line_money(joined_text, [r"qualified\s+dividends"])
    tax_int = _from_additive_forms(("Form 1099-INT",), "taxable_interest_minor") or _extract_tax_line_money(joined_text, [r"taxable\s+interest", r"interest\s+income"])
    net_cap_gain = _from_primary_form("Schedule D", "net_capital_gain_minor") or _from_additive_forms(("Form 1099-B",), "net_capital_gain_minor") or _extract_tax_line_money(joined_text, [r"net\s+capital\s+gain"])
    niit = _from_primary_form("Form 8960", "niit_minor")
    ftc = _from_primary_form("Form 1116", "foreign_tax_credit_minor")
    mort_int = _from_additive_forms(("Form 1098",), "mortgage_interest_minor")
    w2_401k = _from_additive_forms(("Form W-2",), "w2_pretax_401k_minor")
    w2_hsa = _from_additive_forms(("Form W-2",), "w2_pretax_hsa_minor")

    fed_eff_bps = _bps(fed_total_tax, fed_agi)
    ca_eff_bps = _bps(ca_total_tax, ca_agi if ca_agi > 0 else fed_agi)
    comb_eff_bps = _bps(fed_total_tax + ca_total_tax, fed_agi)
    sh_fed_110 = int((Decimal(fed_total_tax) * Decimal("1.10")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)) if fed_total_tax > 0 else 0
    sh_ca_110 = int((Decimal(ca_total_tax) * Decimal("1.10")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)) if ca_total_tax > 0 else 0

    actuals: dict[str, int] = {
        "fed_wages_minor": fed_wages,
        "fed_agi_minor": fed_agi,
        "fed_deduction_minor": fed_deduction,
        "fed_taxable_income_minor": fed_taxable,
        "fed_total_tax_minor": fed_total_tax,
        "fed_withheld_minor": fed_withheld,
        "fed_estimated_paid_minor": fed_est_paid,
        "fed_refund_minor": fed_refund,
        "fed_owed_minor": fed_owed,
        "fed_effective_rate_bps": fed_eff_bps,
        "ca_agi_minor": ca_agi,
        "ca_taxable_income_minor": ca_taxable,
        "ca_total_tax_minor": ca_total_tax,
        "ca_withheld_minor": ca_withheld,
        "ca_refund_minor": ca_refund,
        "ca_owed_minor": ca_owed,
        "ca_effective_rate_bps": ca_eff_bps,
        "combined_effective_rate_bps": comb_eff_bps,
        "ordinary_dividends_minor": ord_divs,
        "qualified_dividends_minor": qual_divs,
        "taxable_interest_minor": tax_int,
        "net_capital_gain_minor": net_cap_gain,
        "niit_minor": niit,
        "foreign_tax_credit_minor": ftc,
        "mortgage_interest_minor": mort_int,
        "safe_harbor_fed_110_minor": sh_fed_110,
        "safe_harbor_ca_110_minor": sh_ca_110,
        "w2_pretax_401k_minor": w2_401k,
        "w2_pretax_hsa_minor": w2_hsa,
    }

    insights: list[dict[str, Any]] = []
    f1040 = _pick_primary_subdoc("Form 1040")
    f540 = _pick_primary_subdoc("CA Form 540", fed_tax_ref=fed_total_tax, fed_agi_ref=fed_agi)
    sched_a = _pick_primary_subdoc("Schedule A")
    f1098 = (sub_by_form.get("Form 1098") or [None])[0]
    f1099_div = (sub_by_form.get("Form 1099-DIV") or sub_by_form.get("Consolidated 1099") or [None])[0]

    if f1040 and fed_total_tax > 0:
        insights.append(
            {
                "id": "fed-effective-rate",
                "title": f"Tax {tax_year} Federal Effective Rate: {fed_eff_bps / 100:.2f}%",
                "detail": f"Federal total tax of ${fed_total_tax / 100:,.2f} on ${fed_agi / 100:,.2f} AGI sets your {tax_year + 1} 110% Federal safe harbor to ${sh_fed_110 / 100:,.2f}.",
                "tone": "info",
                "citation_label": f1040["citation_label"],
                "sub_doc_id": f1040["sub_doc_id"],
                "page_start": f1040["page_start"],
            }
        )
    if f540 and ca_total_tax > 0:
        insights.append(
            {
                "id": "ca-effective-rate",
                "title": f"Tax {tax_year} California Effective Rate: {ca_eff_bps / 100:.2f}%",
                "detail": f"CA Form 540 total tax of ${ca_total_tax / 100:,.2f} sets your {tax_year + 1} 110% California safe harbor to ${sh_ca_110 / 100:,.2f}.",
                "tone": "info",
                "citation_label": f540["citation_label"],
                "sub_doc_id": f540["sub_doc_id"],
                "page_start": f540["page_start"],
            }
        )
    if f1040 and fed_refund > 0:
        insights.append(
            {
                "id": "fed-refund",
                "title": f"Federal Refund Filed: ${fed_refund / 100:,.2f}",
                "detail": f"Withholding (${fed_withheld / 100:,.2f}) exceeded federal tax liability (${fed_total_tax / 100:,.2f}).",
                "tone": "positive",
                "citation_label": f1040["citation_label"],
                "sub_doc_id": f1040["sub_doc_id"],
                "page_start": f1040["page_start"],
            }
        )
    elif f1040 and fed_owed > 0:
        insights.append(
            {
                "id": "fed-owed",
                "title": f"Federal Balance Due: ${fed_owed / 100:,.2f}",
                "detail": f"Consider increasing W-4 withholding or quarterly estimated payments for {tax_year + 1} to avoid underpayment penalties.",
                "tone": "warning",
                "citation_label": f1040["citation_label"],
                "sub_doc_id": f1040["sub_doc_id"],
                "page_start": f1040["page_start"],
            }
        )
    if sched_a or f1098:
        src = sched_a or f1098
        amt = fed_deduction or mort_int
        if src and amt > 0:
            insights.append(
                {
                    "id": "itemized-deductions",
                    "title": f"Deductions Linked (${amt / 100:,.2f})",
                    "detail": f"Extracted from {src['form_type']} and linked into Tax {tax_year} profile.",
                    "tone": "positive",
                    "citation_label": src["citation_label"],
                    "sub_doc_id": src["sub_doc_id"],
                    "page_start": src["page_start"],
                }
            )
    if f1099_div and ord_divs > 0:
        insights.append(
            {
                "id": "portfolio-dividends",
                "title": f"Dividend Income Reported: ${ord_divs / 100:,.2f}",
                "detail": f"Includes ${qual_divs / 100:,.2f} in qualified dividends taxed at preferential long-term rates.",
                "tone": "info",
                "citation_label": f1099_div["citation_label"],
                "sub_doc_id": f1099_div["sub_doc_id"],
                "page_start": f1099_div["page_start"],
            }
        )

    from app.services.finance_invariants import log_invariant_violations, validate_filed_tax_return_invariants

    validation_warnings = log_invariant_violations(
        "tax_packet",
        validate_filed_tax_return_invariants(actuals, tax_year=tax_year),
    )

    return {
        "parser_version": TAX_PACKET_PARSER_VERSION,
        "tax_year": tax_year,
        "page_count": len(pages),
        "actuals": actuals,
        "sub_documents": sub_documents,
        "insights": insights,
        "validation_warnings": validation_warnings,
    }
