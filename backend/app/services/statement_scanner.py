"""Universal Statement PDF + CSV/OFX Scanner & Commit Service (v0.11.0)."""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime, UTC
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, AuditLog, BalanceSnapshot, Category, Holding, ImportBatch, InboxItem, Security, Transaction
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.services.import_service import (
    _parse_csv_bytes,
    _parse_ofx_bytes,
    compute_idempotency_fingerprint,
    sanitize_csv_text,
)
from app.services.pdf_parser import (
    MAX_PDF_BYTES,
    _money_to_minor,
    _parse_flexible_date,
    extract_pdf_layout_and_tables,
    extract_statement_fields,
)
from app.services.rag_service import register_vault_document
from app.services.transfer_matcher import match_internal_transfers
from app.services.xlsx_parser import xlsx_to_csv_bytes

_CUSTODIAN_PRIORITY_KEYWORDS: list[tuple[str, str]] = [
    ("my529", "my529"),
    ("utah educational", "my529"),
    ("uesp", "my529"),
    ("healthequity", "healthequity"),
]

_INSTITUTION_KEYWORDS: list[tuple[str, str]] = [
    ("my529", "my529"),
    ("utah educational", "my529"),
    ("uesp", "my529"),
    ("healthequity", "healthequity"),
    ("chase", "chase"),
    ("jpmorgan", "chase"),
    ("sapphire", "chase"),
    ("freedom", "chase"),
    ("united explorer", "chase"),
    ("marriott bonvoy", "chase"),
    ("ink business", "chase"),
    ("american express", "amex"),
    ("amex", "amex"),
    ("bank of america", "bofa"),
    ("bofa", "bofa"),
    ("wells fargo", "wells_fargo"),
    ("citibank", "citi"),
    ("citi", "citi"),
    ("capital one", "capital_one"),
    ("discover", "discover"),
    ("apple card", "apple_card"),
    ("bilt", "bilt"),
    ("sofi", "sofi"),
    ("ally", "ally"),
    ("fidelity", "fidelity"),
    ("charles schwab", "schwab"),
    ("schwab", "schwab"),
    ("vanguard", "vanguard"),
    ("robinhood", "robinhood"),
    ("stanford federal credit union", "stanford_fcu"),
    ("stanford fcu", "stanford_fcu"),
    ("san francisco fire", "sf_fire"),
]

_CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("Groceries", ("whole foods", "trader joe", "safeway", "kroger", "costco", "grocery", "market")),
    ("Dining", ("starbucks", "chipotle", "doordash", "ubereats", "restaurant", "cafe", "coffee", "bistro", "pizza")),
    ("Shopping", ("amazon", "target", "apple.com", "walmart", "best buy", "nike")),
    ("Travel", ("united", "delta", "american air", "airbnb", "hotel", "marriott", "uber", "lyft")),
    ("Utilities", ("pg&e", "comcast", "xfinity", "verizon", "at&t", "t-mobile", "electric", "water")),
    ("Healthcare", ("cvs", "walgreens", "pharmacy", "dental", "medical", "clinic", "kaiser")),
    ("Payroll / Income", ("payroll", "direct deposit", "salary", "google", "dividend", "interest")),
    ("Transfer", ("transfer", "payment thank you", "autopay", "ach payment")),
]

_TX_LINE_RE = re.compile(
    r"^\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+(.+?)\s+([+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?)(?:\s+([+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?))?\s*$"
)
_HOLDING_LINE_RE = re.compile(
    r"^\s*([A-Z]{2,5})\s+(.+?)\s+([\d,]+(?:\.\d+)?)\s+\$?([\d,]+\.\d{2})\s+\$?([\d,]+\.\d{2})(?:\s+\$?([\d,]+\.\d{2}))?\s*$"
)
_MONEY_TOKEN_RE = re.compile(r"^[+\-]?\(?[+\-]?\$?[\d,]+\.\d{2}\)?$")

_ACCOUNT_BALANCE_PHRASES = (
    "beginning balance",
    "ending balance",
    "opening balance",
    "closing balance",
    "previous balance",
    "new balance",
    "balance forward",
    "daily balance",
    "ending daily balance",
    "statement balance",
    "account balance",
    "current balance",
    "available balance",
    "running balance",
    "ledger balance",
)

_SUMMARY_TOTAL_PHRASES = (
    "total deposits",
    "total withdrawals",
    "total credits",
    "total debits",
    "total additions",
    "total subtractions",
    "total fees",
    "total interest",
    "total payments",
    "subtotal",
    "page total",
    "account summary",
    "balance summary",
    "average balance",
)


def is_account_balance_row(desc: str | None) -> bool:
    """Return True if a statement row is an actual account balance line (not a flow total)."""
    cleaned = re.sub(r"\s+", " ", (desc or "").strip().lower())
    if not cleaned:
        return False
    if cleaned == "balance":
        return True
    return any(phrase in cleaned for phrase in _ACCOUNT_BALANCE_PHRASES)


def is_summary_total_row(desc: str | None) -> bool:
    """Return True if a statement row is a summary/flow total line (Total Deposits, Total Interest, etc.)."""
    cleaned = re.sub(r"\s+", " ", (desc or "").strip().lower())
    if not cleaned:
        return False
    if cleaned == "total":
        return True
    return any(phrase in cleaned for phrase in _SUMMARY_TOTAL_PHRASES)


def is_balance_or_summary_row(desc: str | None) -> bool:
    """Return True if a statement row description is a balance or summary line rather than a transaction."""
    return is_account_balance_row(desc) or is_summary_total_row(desc)


def suggest_category(description: str, amount_minor: int) -> str:
    from app.services.category_normalizer import canonical_category_name

    low = description.lower()
    for cat, kws in _CATEGORY_KEYWORDS:
        if any(kw in low for kw in kws):
            return canonical_category_name(cat)
    return canonical_category_name("Income" if amount_minor > 0 else "Other")


_INSTITUTION_REGEX_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bmy529\b", re.IGNORECASE), "my529"),
    (re.compile(r"\butah\s+educational\b", re.IGNORECASE), "my529"),
    (re.compile(r"\buesp\b", re.IGNORECASE), "my529"),
    (re.compile(r"\bhealthequity\b", re.IGNORECASE), "healthequity"),
    (re.compile(r"\bchase\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bjpmorgan\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bsapphire\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bfreedom\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bunited\s+explorer\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bmarriott\s+bonvoy\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bink\s+business\b", re.IGNORECASE), "chase"),
    (re.compile(r"\bamerican\s+express\b", re.IGNORECASE), "amex"),
    (re.compile(r"\bamex\b", re.IGNORECASE), "amex"),
    (re.compile(r"\bbank\s+of\s+america\b", re.IGNORECASE), "bofa"),
    (re.compile(r"\bbofa\b", re.IGNORECASE), "bofa"),
    (re.compile(r"\bwells\s+fargo\b", re.IGNORECASE), "wells_fargo"),
    (re.compile(r"\bcitibank\b", re.IGNORECASE), "citi"),
    (re.compile(r"\bciti\b", re.IGNORECASE), "citi"),
    (re.compile(r"\bcapital\s+one\b", re.IGNORECASE), "capital_one"),
    (re.compile(r"\bdiscover\b", re.IGNORECASE), "discover"),
    (re.compile(r"\bapple\s+card\b", re.IGNORECASE), "apple_card"),
    (re.compile(r"\bbilt\b", re.IGNORECASE), "bilt"),
    (re.compile(r"\bsofi\b", re.IGNORECASE), "sofi"),
    (re.compile(r"\bally\s+(?:bank|invest|financial|auto)\b", re.IGNORECASE), "ally"),
    (re.compile(r"\bfidelity\b", re.IGNORECASE), "fidelity"),
    (re.compile(r"\bcharles\s+schwab\b", re.IGNORECASE), "schwab"),
    (re.compile(r"\bschwab\b", re.IGNORECASE), "schwab"),
    (re.compile(r"\bvanguard\b", re.IGNORECASE), "vanguard"),
    (re.compile(r"\brobinhood\b", re.IGNORECASE), "robinhood"),
    (re.compile(r"\bstanford\s+federal\s+credit\s+union\b", re.IGNORECASE), "stanford_fcu"),
    (re.compile(r"\bstanford\s+fcu\b", re.IGNORECASE), "stanford_fcu"),
    (re.compile(r"\bsan\s+francisco\s+fire\b", re.IGNORECASE), "sf_fire"),
]


def detect_institution(text: str) -> str | None:
    low = text.lower()
    for kw, inst_id in _CUSTODIAN_PRIORITY_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", low):
            return inst_id
    best: tuple[int, int, int, str] | None = None
    for idx, (pat, inst_id) in enumerate(_INSTITUTION_REGEX_RULES):
        m = pat.search(text)
        if m is not None:
            cand = (m.start(), -(m.end() - m.start()), idx, inst_id)
            if best is None or cand < best:
                best = cand
    return best[3] if best is not None else None


def detect_statement_kind(text: str, hint: str | None = None) -> str:
    if hint in ("bank", "credit_card", "portfolio"):
        return hint
    low = text.lower()
    if any(k in low for k in ("holdings", "market value", "cost basis", "shares", "brokerage", "401(k)", "ira", "my529", "hsa")):
        return "portfolio"
    if any(k in low for k in ("credit card", "minimum payment", "credit limit", "new balance", "purchases", "sapphire", "freedom")):
        return "credit_card"
    return "bank"


def _parse_short_date(raw: str, fallback_year: int) -> str | None:
    iso = _parse_flexible_date(raw)
    if iso:
        return iso
    m = re.match(r"^(\d{1,2})/(\d{1,2})$", raw.strip())
    if m:
        try:
            return date(fallback_year, int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return None
    return None


def _normalize_tx_amount(raw_amount: str, description: str, statement_kind: str) -> int:
    val = _money_to_minor(raw_amount)
    if statement_kind == "credit_card":
        low = description.lower()
        is_payment_or_credit = any(k in low for k in ("payment", "credit", "refund", "autopay"))
        if val > 0 and not is_payment_or_credit:
            return -val
        if val < 0 and is_payment_or_credit:
            return -val
    return val


@dataclass
class StoredStatementPreview:
    token: str
    user_id: str
    payload: dict[str, Any]
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class StatementPreviewStore:
    def __init__(self) -> None:
        self._items: dict[str, StoredStatementPreview] = {}

    def put(self, user_id: str, payload: dict[str, Any]) -> str:
        token = payload.get("preview_token") or secrets.token_urlsafe(24)
        payload["preview_token"] = token
        self._items[token] = StoredStatementPreview(token=token, user_id=user_id, payload=payload)
        return token

    def get(self, token: str, user_id: str) -> dict[str, Any] | None:
        item = self._items.get(token)
        if item is None or item.user_id != user_id:
            return None
        return item.payload

    def pop(self, token: str, user_id: str) -> dict[str, Any] | None:
        item = self._items.get(token)
        if item is None or item.user_id != user_id:
            return None
        return self._items.pop(token).payload


def _dedupe_transactions(db: Session, account_id: str | None, txs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not account_id or not txs:
        return txs
    existing_fps = set(
        db.scalars(select(Transaction.idempotency_fingerprint).where(Transaction.account_id == account_id))
    )
    ordinal_counts: dict[tuple[str, int, str], int] = {}
    for tx in txs:
        dt = date.fromisoformat(tx["posted_date"])
        desc_norm = re.sub(r"\s+", " ", tx["description"].strip().lower())
        key = (tx["posted_date"], tx["amount_minor"], desc_norm)
        ordinal_counts[key] = ordinal_counts.get(key, 0) + 1
        fp = compute_idempotency_fingerprint(account_id, dt, tx["amount_minor"], tx["description"], ordinal_counts[key])
        tx["is_duplicate"] = fp in existing_fps
    return txs


def scan_statement_bytes(
    db: Session,
    filename: str,
    content: bytes,
    account_id: str | None = None,
    statement_kind_hint: str | None = None,
) -> dict[str, Any]:
    """Scan a PDF, CSV, or OFX/QFX statement locally and return a structured preview."""
    if len(content) > MAX_PDF_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Statement file exceeds 10 MB limit.", status_code=413)

    lower_name = filename.lower()
    if lower_name.endswith(".xlsx") or content.startswith(b"PK\x03\x04"):
        content = xlsx_to_csv_bytes(content)
        lower_name = lower_name.removesuffix(".xlsx") + ".csv"
    is_pdf = lower_name.endswith(".pdf") or content.startswith(b"%PDF-")

    transactions: list[dict[str, Any]] = []
    holdings: list[dict[str, Any]] = []
    warnings: list[str] = []
    ending_balance_minor: int | None = None
    net_contributions_minor = 0
    statement_date = date.today().isoformat()
    detected_institution: str | None = None
    statement_kind = statement_kind_hint if statement_kind_hint in ("bank", "credit_card", "portfolio") else "bank"
    page_count = 1
    raw_line_count = 0
    parser_name = "csv_ofx"

    if not is_pdf and lower_name.endswith((".csv", ".ofx", ".qfx")):
        from app.services.ingestion.extractors import detect_deposit_bank

        detected_institution = detect_deposit_bank(filename, content[:4096].decode("utf-8-sig", errors="replace"))

    if is_pdf:
        parser_name = "pdfplumber_table"
        lines, tables, page_count = extract_pdf_layout_and_tables(content)
        raw_line_count = len(lines)
        full_text = "\n".join(lines)
        detected_institution = detect_institution(full_text)
        statement_kind = detect_statement_kind(full_text, statement_kind_hint)

        # Statement date
        dt_match = re.search(
            r"(?:Statement\s*Date|Closing\s*Date|As\s*of|Period\s*End(?:ing)?)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})",
            full_text,
            re.IGNORECASE,
        )
        if dt_match:
            parsed_st_dt = _parse_flexible_date(dt_match.group(1))
            if parsed_st_dt:
                statement_date = parsed_st_dt

        fallback_year = int(statement_date[:4])

        # Ending balance & portfolio fields
        stmt_fields, _ = extract_statement_fields(full_text)
        if "ending_value_minor" in stmt_fields:
            ending_balance_minor = stmt_fields["ending_value_minor"]
        if "net_contributions_minor" in stmt_fields:
            net_contributions_minor = stmt_fields["net_contributions_minor"]

        if ending_balance_minor is None:
            bal_match = re.search(
                r"(?:New\s*Balance|Ending\s*Balance|Total\s*Portfolio\s*Value|Account\s*Balance|Statement\s*Balance)\s*[:\-]?\s*\$?(-?[\d,]+\.\d{2})",
                full_text,
                re.IGNORECASE,
            )
            if bal_match:
                ending_balance_minor = _money_to_minor(bal_match.group(1))

        # Parse structured tables first
        seen_tx_keys: set[tuple[str, str, int]] = set()
        seen_symbols: set[str] = set()

        for tbl in tables:
            for row in tbl:
                cells = [c.strip() for c in row if c and c.strip()]
                if len(cells) < 3:
                    continue
                # Try holding row: Symbol | Name | Qty | Price | Market Value | [Cost Basis]
                if re.match(r"^[A-Z]{2,5}$", cells[0]) and _MONEY_TOKEN_RE.match(cells[-1]):
                    sym = cells[0]
                    if sym not in seen_symbols:
                        try:
                            nums = [c for c in cells[2:] if re.match(r"^\(?-?\$?[\d,]+(?:\.\d+)?\)?$", c)]
                            if len(nums) >= 3:
                                qty = str(Decimal(nums[0].replace(",", "")))
                                price = str(Decimal(nums[1].replace("$", "").replace(",", "")))
                                mv = _money_to_minor(nums[2])
                                cb = _money_to_minor(nums[3]) if len(nums) >= 4 else mv
                                holdings.append(
                                    {
                                        "symbol": sym,
                                        "name": sanitize_csv_text(cells[1]),
                                        "quantity_decimal": qty,
                                        "unit_price_decimal": price,
                                        "market_value_minor": mv,
                                        "cost_basis_minor": cb,
                                    }
                                )
                                seen_symbols.add(sym)
                                continue
                        except Exception:
                            pass

                # Try transaction row: Date | Description | ... | Amount [| RunningBalance]
                parsed_dt = _parse_short_date(cells[0], fallback_year)
                if parsed_dt and _MONEY_TOKEN_RE.match(cells[-1]):
                    if len(cells) >= 4 and _MONEY_TOKEN_RE.match(cells[-2]):
                        amt_cell = cells[-2]
                        desc = sanitize_csv_text(" ".join(cells[1:-2]))
                    else:
                        amt_cell = cells[-1]
                        desc = sanitize_csv_text(" ".join(cells[1:-1]))
                    if desc and not re.match(r"^(date|posted|description|amount)$", desc, re.IGNORECASE):
                        amt = _normalize_tx_amount(amt_cell, desc, statement_kind)
                        if is_balance_or_summary_row(desc):
                            continue
                        k = (parsed_dt, desc, amt)
                        if k not in seen_tx_keys:
                            seen_tx_keys.add(k)
                            transactions.append(
                                {
                                    "posted_date": parsed_dt,
                                    "description": desc,
                                    "amount_minor": amt,
                                    "suggested_category": suggest_category(desc, amt),
                                    "is_duplicate": False,
                                }
                            )

        # Fallback line-level extraction for PDFs without table borders
        for ln in lines:
            hm = _HOLDING_LINE_RE.match(ln)
            if hm and hm.group(1) not in seen_symbols:
                sym = hm.group(1)
                try:
                    mv = _money_to_minor(hm.group(5))
                    cb = _money_to_minor(hm.group(6)) if hm.group(6) else mv
                    holdings.append(
                        {
                            "symbol": sym,
                            "name": sanitize_csv_text(hm.group(2)),
                            "quantity_decimal": str(Decimal(hm.group(3).replace(",", ""))),
                            "unit_price_decimal": str(Decimal(hm.group(4).replace(",", ""))),
                            "market_value_minor": mv,
                            "cost_basis_minor": cb,
                        }
                    )
                    seen_symbols.add(sym)
                    continue
                except Exception:
                    pass

            tm = _TX_LINE_RE.match(ln)
            if tm:
                parsed_dt = _parse_short_date(tm.group(1), fallback_year)
                if parsed_dt:
                    desc = sanitize_csv_text(tm.group(2))
                    if is_balance_or_summary_row(desc):
                        continue
                    amt = _normalize_tx_amount(tm.group(3), desc, statement_kind)
                    k = (parsed_dt, desc, amt)
                    if k not in seen_tx_keys:
                        seen_tx_keys.add(k)
                        transactions.append(
                            {
                                "posted_date": parsed_dt,
                                "description": desc,
                                "amount_minor": amt,
                                "suggested_category": suggest_category(desc, amt),
                                "is_duplicate": False,
                            }
                        )

        if not holdings and any(tok in full_text.lower() for tok in ("my529", "utah educational", "uesp")):
            holdings.extend(
                extract_my529_statement_holdings(
                    full_text,
                    tables=tables,
                    ending_value_minor=ending_balance_minor,
                )
            )

        if holdings and not transactions and statement_kind_hint is None:
            statement_kind = "portfolio"
    elif lower_name.endswith((".ofx", ".qfx")):
        parser_name = "defusedxml_ofx"
        rows, ofx_warnings = _parse_ofx_bytes(content, account_id or "preview")
        warnings.extend(ofx_warnings)
        raw_line_count = len(content.splitlines())
        for r in rows:
            transactions.append(
                {
                    "posted_date": r.posted_date.isoformat(),
                    "description": r.description_raw,
                    "amount_minor": r.amount_minor,
                    "suggested_category": suggest_category(r.description_raw, r.amount_minor),
                    "is_duplicate": False,
                }
            )
    elif lower_name.endswith(".csv"):
        parser_name = "csv_dict_reader"
        rows, csv_warnings = _parse_csv_bytes(content, account_id or "preview", detected_institution or "generic_csv", None)
        warnings.extend(csv_warnings)
        raw_line_count = len(content.splitlines())
        for r in rows:
            transactions.append(
                {
                    "posted_date": r.posted_date.isoformat(),
                    "description": r.description_raw,
                    "amount_minor": r.amount_minor,
                    "suggested_category": suggest_category(r.description_raw, r.amount_minor),
                    "is_duplicate": False,
                }
            )
    else:
        raise ApiError("VALIDATION_ERROR", "Unsupported file type. Upload a PDF, CSV, OFX, or QFX statement.", status_code=422)

    if not transactions and not holdings and ending_balance_minor is None:
        warnings.append("No transactions, holdings, or ending balance detected in statement.")

    transactions = _dedupe_transactions(db, account_id, transactions)
    preview_token = secrets.token_urlsafe(24)

    return {
        "preview_token": preview_token,
        "filename": filename,
        "statement_kind": statement_kind,
        "detected_institution": detected_institution,
        "statement_date": statement_date,
        "ending_balance_minor": ending_balance_minor,
        "transactions": transactions,
        "holdings": holdings,
        "net_contributions_minor": net_contributions_minor,
        "diagnostics": {
            "parser": parser_name,
            "page_count": page_count,
            "raw_line_count": raw_line_count,
            "extracted_tx_count": len(transactions),
            "extracted_holding_count": len(holdings),
            "warnings": warnings,
        },
    }


def is_plaid_linked_account(acc: Account) -> bool:
    """Return True if account is linked to Plaid or an aggregator connection."""
    return acc.connection_id is not None or (acc.external_account_id or "").startswith("plaid:")


def _can_update_live_balance_from_doc(acc: Account, new_balance_minor: int | None) -> bool:
    """Only update an account's live balance from a document when safe.

    Plaid-linked accounts are ALWAYS sole authority for live balances (even at $0).
    Manual accounts never get zeroed out by a $0/missing parsed ending value.
    """
    if is_plaid_linked_account(acc):
        return False
    if new_balance_minor is None or (new_balance_minor <= 0 and acc.current_balance_minor > 0):
        return False
    return True


def get_plaid_tx_coverage_start(db: Session, acc: Account) -> date | None:
    """Return earliest non-removed Plaid transaction date for acc, or None if Plaid sends 0 txns."""
    if not is_plaid_linked_account(acc):
        return None
    return db.scalar(
        select(func.min(Transaction.posted_date)).where(
            and_(
                Transaction.account_id == acc.id,
                Transaction.status.notin_(("removed", "split_parent")),
                or_(
                    Transaction.external_tx_id.like("plaid:%"),
                    Transaction.external_tx_id.like("plaid_inv:%"),
                ),
            )
        )
    )


def commit_statement_preview(
    db: Session,
    store: StatementPreviewStore,
    ctx: ViewerContext,
    account: Account,
    preview_token: str,
) -> dict[str, Any]:
    """Commit a scanned statement preview (from memory store or InboxItem) to an owned account."""
    user_id = ctx.user_id
    household_id = ctx.household_id
    preview = store.pop(preview_token, user_id)
    inbox_item: InboxItem | None = None
    if preview is None:
        inbox_item = db.scalar(
            select(InboxItem).where(
                and_(
                    InboxItem.household_id == household_id,
                    InboxItem.preview_token == preview_token,
                    InboxItem.status == "pending",
                )
            )
        )
        if inbox_item is None:
            raise ApiError("NOT_FOUND", "Statement preview token not found or already committed.", status_code=404)
        preview = json.loads(inbox_item.preview_json)

    txs = preview.get("transactions", [])
    holdings = preview.get("holdings", [])
    ending_balance_minor = preview.get("ending_balance_minor")
    statement_date = date.fromisoformat(preview.get("statement_date") or date.today().isoformat())

    batch = ImportBatch(
        household_id=household_id,
        owner_user_id=user_id,
        account_id=account.id,
        preset_id="statement_pdf",
        inserted_count=0,
        skipped_duplicate_count=0,
    )
    db.add(batch)
    db.flush()

    cat_by_name = {
        c.name.lower(): c.id
        for c in db.scalars(select(Category).where(Category.household_id == household_id))
    }

    existing_fps = set(
        db.scalars(select(Transaction.idempotency_fingerprint).where(Transaction.account_id == account.id))
    )
    plaid_tx_start = get_plaid_tx_coverage_start(db, account)
    ordinal_counts: dict[tuple[str, int, str], int] = {}
    inserted_txns = 0
    skipped_duplicates = 0
    skipped_plaid_covered = 0

    for tx in txs:
        dt = date.fromisoformat(tx["posted_date"])
        if plaid_tx_start is not None and dt >= plaid_tx_start:
            skipped_plaid_covered += 1
            continue
        amt = int(tx["amount_minor"])
        desc = str(tx["description"])
        desc_norm = re.sub(r"\s+", " ", desc.strip().lower())
        key = (tx["posted_date"], amt, desc_norm)
        ordinal_counts[key] = ordinal_counts.get(key, 0) + 1
        fp = compute_idempotency_fingerprint(account.id, dt, amt, desc, ordinal_counts[key])
        if fp in existing_fps:
            skipped_duplicates += 1
            continue
        existing_fps.add(fp)
        sugg_cat = str(tx.get("suggested_category") or "Other").lower()
        cat_id = cat_by_name.get(sugg_cat)
        db.add(
            Transaction(
                household_id=household_id,
                account_id=account.id,
                import_batch_id=batch.id,
                posted_date=dt,
                amount_minor=amt,
                currency=account.currency,
                merchant_raw=desc[:255],
                merchant_normalized=desc[:255],
                description_raw=desc,
                category_id=cat_id,
                idempotency_fingerprint=fp,
                notes=f"Statement PDF ({preview.get('filename') or 'statement.pdf'})",
                is_reviewed=False,
            )
        )
        inserted_txns += 1

    batch.inserted_count = inserted_txns
    batch.skipped_duplicate_count = skipped_duplicates

    updated_holdings = 0
    for h in holdings:
        sym = str(h["symbol"]).upper()
        sec = db.scalar(select(Security).where(Security.symbol == sym))
        if sec is None:
            sec = Security(
                symbol=sym,
                name=str(h["name"])[:160],
                asset_class="us_equity",
                currency=account.currency,
            )
            db.add(sec)
            db.flush()

        existing_h = db.scalar(
            select(Holding).where(and_(Holding.account_id == account.id, Holding.security_id == sec.id))
        )
        qty_dec = str(Decimal(str(h["quantity_decimal"])))
        price_dec = str(Decimal(str(h["unit_price_decimal"])))
        mv = int(h["market_value_minor"])
        cb = int(h.get("cost_basis_minor", mv))
        if existing_h is None:
            db.add(
                Holding(
                    account_id=account.id,
                    security_id=sec.id,
                    quantity_decimal=qty_dec,
                    unit_price_decimal=price_dec,
                    market_value_minor=mv,
                    cost_basis_minor=cb,
                    quote_source="statement_pdf",
                )
            )
        else:
            existing_h.quantity_decimal = qty_dec
            existing_h.unit_price_decimal = price_dec
            existing_h.market_value_minor = mv
            existing_h.cost_basis_minor = cb
            existing_h.quote_source = "statement_pdf"
        updated_holdings += 1

    prev_bal = account.current_balance_minor
    if ending_balance_minor is not None:
        end_minor = int(ending_balance_minor)
        if _can_update_live_balance_from_doc(account, end_minor):
            account.current_balance_minor = end_minor
        if not (end_minor <= 0 and prev_bal > 0) and not (is_plaid_linked_account(account) and statement_date >= date.today()):
            existing_snap = db.scalar(
                select(BalanceSnapshot).where(
                    and_(BalanceSnapshot.account_id == account.id, BalanceSnapshot.snapshot_date == statement_date)
                )
            )
            if existing_snap is not None:
                if (existing_snap.source or "") not in ("manual", "manual_verified", "plaid", "sync"):
                    existing_snap.balance_minor = end_minor
                    existing_snap.source = "statement_pdf"
            else:
                db.add(
                    BalanceSnapshot(
                        account_id=account.id,
                        snapshot_date=statement_date,
                        balance_minor=end_minor,
                        source="statement_pdf",
                    )
                )

    if inbox_item is not None:
        inbox_item.status = "committed"

    match_internal_transfers(db, ctx)
    stmt_kind = preview.get("statement_kind", "bank")
    doc_cat = "portfolio_statements" if stmt_kind == "portfolio" else "bank_credit_statements"
    raw_lines = [f"{preview.get('filename', 'statement')} ({stmt_kind}) ending_balance_minor={ending_balance_minor}"]
    raw_lines.extend(f"{tx['posted_date']} {tx['description']} {tx['amount_minor']}" for tx in txs[:100])
    raw_lines.extend(f"{h['symbol']} {h['name']} {h['market_value_minor']}" for h in holdings[:100])
    register_vault_document(
        db,
        ctx,
        filename=str(preview.get("filename") or "statement.pdf"),
        content_bytes=json.dumps(preview).encode("utf-8"),
        category=doc_cat,
        title=f"{account.name} Statement {statement_date.isoformat()}",
        document_date=statement_date.isoformat(),
        series_key=f"{account.id}-statement",
        visibility=account.visibility or "household",
        structured_summary={
            "statement_kind": stmt_kind,
            "ending_balance_minor": ending_balance_minor,
            "inserted_txns": inserted_txns,
            "updated_holdings": updated_holdings,
        },
        raw_text="\n".join(raw_lines),
        commit=False,
    )
    db.add(
        AuditLog(
            household_id=household_id,
            actor_user_id=user_id,
            action="statement.commit",
            target_type="account",
            target_id=account.id,
            metadata_json=json.dumps(
                {
                    "inserted_txns": inserted_txns,
                    "skipped_duplicates": skipped_duplicates,
                    "updated_holdings": updated_holdings,
                    "ending_balance_minor": ending_balance_minor,
                }
            ),
        )
    )
    db.commit()

    return {
        "account_id": account.id,
        "inserted_txns": inserted_txns,
        "skipped_duplicates": skipped_duplicates,
        "skipped_plaid_covered_txns": skipped_plaid_covered,
        "updated_holdings": updated_holdings,
        "ending_balance_minor": ending_balance_minor,
    }


_MY529_SKIP_ROW_RE = re.compile(
    r"^(?:total|account\s+total|subtotal|grand\s+total|plan\s+total|portfolio\s+total|investment\s+option|option\s+name|fund\s+name|underlying\s+fund|ending\s+balance|ending\s+value|market\s+value|allocation)\b",
    re.IGNORECASE,
)
_MY529_DATE_PREFIX_RE = re.compile(r"^\d{1,4}[-/]\d{1,2}(?:[-/]\d{1,4})?\b")
_MY529_NUM_RE = re.compile(r"^\(?-?\$?[\d,]+(?:\.\d+)?\)?$")
_MY529_PCT_RE = re.compile(r"^\d+(?:\.\d+)?%$")


def _map_my529_option(name: str) -> tuple[str, str]:
    low = name.lower()
    if "vanguard total stock market" in low or "total stock market" in low:
        return "VTI", "us_equity"
    if "vanguard institutional index" in low or "s&p 500" in low:
        return "VOO", "us_equity"
    if "vanguard total international" in low or "international stock" in low:
        return "VXUS", "intl_equity"
    if any(k in low for k in ("vanguard total bond", "pimco", "short-term bond", "intermediate bond")):
        return "BND", "bonds"
    if any(k in low for k in ("fdic", "stable value", "money market")):
        return "CASH", "cash"
    ed_m = re.search(r"(?:enrollment\s+date|target\s+enrollment)\s*(\d{4})", low)
    if ed_m:
        return f"MY529-ED{ed_m.group(1)}", "target_date"
    if "global equity" in low:
        return "MY529-GEQ", "us_equity"
    if "customized age-based" in low or "age-based" in low:
        return "MY529-AGE", "target_date"
    if "customized static" in low:
        return "MY529-STAT", "target_date"
    slug = re.sub(r"[^A-Z0-9]+", "", name.upper())[:8]
    return (f"MY529-{slug}" if slug else "MY529-OPT"), "target_date"


def _add_or_merge_my529_holding(
    holdings_by_sym: dict[str, dict[str, Any]],
    *,
    symbol: str,
    name: str,
    asset_class: str,
    qty_dec: str,
    price_dec: str,
    mv_minor: int,
) -> None:
    if mv_minor <= 0:
        return
    existing = holdings_by_sym.get(symbol)
    if existing is None:
        holdings_by_sym[symbol] = {
            "symbol": symbol,
            "name": sanitize_csv_text(name)[:160],
            "asset_class": asset_class,
            "quantity_decimal": qty_dec,
            "unit_price_decimal": price_dec,
            "market_value_minor": mv_minor,
            "cost_basis_minor": mv_minor,
            "quote_source": "statement",
        }
    else:
        total_mv = int(existing["market_value_minor"]) + mv_minor
        existing["market_value_minor"] = total_mv
        existing["cost_basis_minor"] = total_mv
        if existing["quantity_decimal"] == "1" and qty_dec == "1":
            existing["unit_price_decimal"] = f"{Decimal(total_mv) / Decimal(100):.2f}"
        else:
            try:
                q_sum = Decimal(existing["quantity_decimal"]) + Decimal(qty_dec)
                existing["quantity_decimal"] = str(q_sum)
                if q_sum > 0:
                    existing["unit_price_decimal"] = f"{(Decimal(total_mv) / Decimal(100) / q_sum):.4f}"
            except Exception:
                pass


def extract_my529_statement_holdings(
    text: str,
    tables: list[list[list[str]]] | None = None,
    ending_value_minor: int | None = None,
) -> list[dict[str, Any]]:
    """Extract ticker-less my529 option/fund holdings from PDF tables/text, with statement-total fallback."""
    holdings_by_sym: dict[str, dict[str, Any]] = {}
    seen_labels: set[str] = set()

    for tbl in tables or []:
        for row in tbl:
            cells = [c.strip() for c in row if c and c.strip()]
            if len(cells) < 2:
                continue
            label = cells[0]
            low_label = label.lower()
            if (
                _MY529_SKIP_ROW_RE.match(low_label)
                or low_label.endswith(" total")
                or _MY529_DATE_PREFIX_RE.match(label)
                or _MY529_NUM_RE.match(label)
            ):
                continue

            tail = cells[1:]
            money_vals = [c for c in tail if _MONEY_TOKEN_RE.match(c)]
            num_vals = [c for c in tail if _MY529_NUM_RE.match(c)]
            if not money_vals:
                continue

            sym, asset_class = _map_my529_option(label)
            mv_minor: int | None = None
            qty_dec = "1"
            price_dec = "0.00"
            try:
                if len(num_vals) == 3 and not any(_MY529_PCT_RE.match(c) for c in tail):
                    # (Option/Fund Name, Units/Shares, NAV, Ending Value)
                    qty_dec = str(Decimal(num_vals[0].replace("$", "").replace(",", "")))
                    price_dec = str(Decimal(num_vals[1].replace("$", "").replace(",", "")))
                    mv_minor = _money_to_minor(num_vals[2])
                else:
                    # (Option/Fund Name, Beg, Contribs, Earnings, Ending) or (Fund, Alloc %, Market Value) or (Fund, Value)
                    mv_minor = _money_to_minor(money_vals[-1])
                    price_dec = f"{Decimal(mv_minor) / Decimal(100):.2f}"
            except Exception:
                continue

            if mv_minor is not None and mv_minor > 0:
                seen_labels.add(low_label)
                _add_or_merge_my529_holding(
                    holdings_by_sym,
                    symbol=sym,
                    name=label,
                    asset_class=asset_class,
                    qty_dec=qty_dec,
                    price_dec=price_dec,
                    mv_minor=mv_minor,
                )

    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m_units = re.match(
            r"^([A-Za-z][A-Za-z0-9\s,&/\-\.\(\)]{3,80}?)\s+([\d,]+\.\d{1,6})\s+\$?([\d,]+\.\d{2,4})\s+\$?([\d,]+\.\d{2})\s*$",
            ln,
        )
        m_cols = re.match(
            r"^([A-Za-z][A-Za-z0-9\s,&/\-\.\(\)]{3,80}?)\s+(?:\$?[\(\)-]?[\d,]+\.\d{2}\s+){2,4}\$?([\d,]+\.\d{2})\s*$",
            ln,
        )
        m_alloc = re.match(
            r"^([A-Za-z][A-Za-z0-9\s,&/\-\.\(\)]{3,80}?)\s+\d+(?:\.\d+)?%\s+\$?([\d,]+\.\d{2})\s*$",
            ln,
        )

        label: str | None = None
        qty_dec = "1"
        price_dec = "0.00"
        mv_minor = 0

        if m_units:
            label = m_units.group(1).strip()
            qty_dec = str(Decimal(m_units.group(2).replace(",", "")))
            price_dec = str(Decimal(m_units.group(3).replace(",", "")))
            mv_minor = _money_to_minor(m_units.group(4))
        elif m_cols:
            label = m_cols.group(1).strip()
            mv_minor = _money_to_minor(m_cols.group(2))
            price_dec = f"{Decimal(mv_minor) / Decimal(100):.2f}"
        elif m_alloc:
            label = m_alloc.group(1).strip()
            mv_minor = _money_to_minor(m_alloc.group(2))
            price_dec = f"{Decimal(mv_minor) / Decimal(100):.2f}"

        if not label:
            continue
        low_label = label.lower()
        if (
            low_label in seen_labels
            or _MY529_SKIP_ROW_RE.match(low_label)
            or low_label.endswith(" total")
            or _MY529_DATE_PREFIX_RE.match(label)
        ):
            continue
        sym, asset_class = _map_my529_option(label)
        seen_labels.add(low_label)
        _add_or_merge_my529_holding(
            holdings_by_sym,
            symbol=sym,
            name=label,
            asset_class=asset_class,
            qty_dec=qty_dec,
            price_dec=price_dec,
            mv_minor=mv_minor,
        )

    if not holdings_by_sym and ending_value_minor is not None and ending_value_minor > 0:
        ed_m = re.search(r"(?:enrollment\s+date|target\s+enrollment)\s*(\d{4})", text, re.IGNORECASE)
        if ed_m:
            sym = f"MY529-ED{ed_m.group(1)}"
            opt_name = f"my529 Enrollment Date {ed_m.group(1)}"
        else:
            sym = "MY529-PLAN"
            opt_name = "my529 College Savings Plan"
        _add_or_merge_my529_holding(
            holdings_by_sym,
            symbol=sym,
            name=opt_name,
            asset_class="target_date",
            qty_dec="1",
            price_dec=f"{Decimal(ending_value_minor) / Decimal(100):.2f}",
            mv_minor=ending_value_minor,
        )

    return list(holdings_by_sym.values())
