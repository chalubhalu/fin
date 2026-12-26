"""Guided CSV & XXE-safe OFX/QFX import service (SEC-09)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import secrets
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_EVEN

import defusedxml.ElementTree as DET
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from app.db.models import Account, ImportBatch, Transaction
from app.errors import ApiError

IMPORT_PRESETS = [
    {"preset_id": "stanford_fcu", "label": "Stanford FCU (CSV)", "format": "csv", "institution_id": "stanford_fcu"},
    {"preset_id": "robinhood_banking", "label": "Robinhood Banking (CSV)", "format": "csv", "institution_id": "robinhood_banking"},
    {"preset_id": "robinhood_brokerage", "label": "Robinhood App (CSV)", "format": "csv", "institution_id": "robinhood_brokerage"},
    {"preset_id": "schwab", "label": "Charles Schwab (CSV)", "format": "csv", "institution_id": "schwab"},
    {"preset_id": "vanguard", "label": "Vanguard (CSV)", "format": "csv", "institution_id": "vanguard"},
    {"preset_id": "my529", "label": "my529 Utah 529 (CSV)", "format": "csv", "institution_id": "my529"},
    {"preset_id": "healthequity", "label": "HealthEquity HSA (CSV)", "format": "csv", "institution_id": "healthequity"},
    {"preset_id": "chase", "label": "Chase (CSV)", "format": "csv", "institution_id": "chase"},
    {"preset_id": "sofi", "label": "SoFi Checking / Savings (CSV)", "format": "csv", "institution_id": "sofi"},
    {"preset_id": "marcus", "label": "Marcus High-Yield Savings (CSV)", "format": "csv", "institution_id": "marcus"},
    {"preset_id": "generic_csv", "label": "Generic CSV (Custom Column Mapping)", "format": "csv", "institution_id": None},
    {"preset_id": "ofx_qfx", "label": "OFX / QFX Statement", "format": "ofx", "institution_id": None},
]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_text(value: str) -> str:
    """Neutralize spreadsheet formula-injection payloads on text fields (SEC-09)."""
    cleaned = value.strip()
    if cleaned and cleaned[0] in _FORMULA_PREFIXES and not re.match(r"^-[0-9]", cleaned):
        return "'" + cleaned
    return cleaned


def _parse_date_str(raw: str) -> date:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(s[:8] if s[:8].isdigit() else s[:10], fmt).date()
        except ValueError:
            continue
    raise ApiError("PARSE_ERROR", f"Unrecognized date format: {raw!r}", status_code=422)


def _parse_amount_minor(raw: str, invert: bool = False) -> int:
    s = raw.strip().replace("$", "").replace(",", "").replace(" ", "")
    if not s:
        raise ApiError("PARSE_ERROR", "Empty amount field", status_code=422)
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        dec = Decimal(s)
    except Exception:
        raise ApiError("PARSE_ERROR", f"Invalid monetary amount: {raw!r}", status_code=422)
    if invert:
        dec = -dec
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def compute_idempotency_fingerprint(
    account_id: str,
    posted_date: date,
    amount_minor: int,
    description_raw: str,
    daily_ordinal: int,
) -> str:
    norm_desc = re.sub(r"\s+", " ", description_raw.strip().lower())
    payload = f"{account_id}|{posted_date.isoformat()}|{amount_minor}|{norm_desc}|{daily_ordinal}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class ParsedRow:
    posted_date: date
    amount_minor: int
    description_raw: str
    merchant_normalized: str
    external_tx_id: str | None
    idempotency_fingerprint: str
    is_duplicate: bool = False


def _extract_col(row: dict[str, str], candidates: tuple[str, ...]) -> str | None:
    lowered = {k.strip().lower(): v for k, v in row.items() if k is not None}
    for cand in candidates:
        if cand.lower() in lowered and lowered[cand.lower()].strip() != "":
            return lowered[cand.lower()]
    return None


def _parse_csv_bytes(
    content: bytes,
    account_id: str,
    preset_id: str,
    column_mapping: dict[str, str] | None,
) -> tuple[list[ParsedRow], list[str]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")

    date_cols = (column_mapping["date"],) if column_mapping and "date" in column_mapping else (
        "Posting Date", "Transaction Date", "Date", "Trade Date", "Activity Date", "Posted Date",
    )
    desc_cols = (column_mapping["description"],) if column_mapping and "description" in column_mapping else (
        "Description", "Transaction", "Payee", "Merchant", "Activity", "Transaction Description",
        "Investment Option", "Investment Name", "Investment", "Name", "Transaction Type", "Action",
    )
    amt_cols = (column_mapping["amount"],) if column_mapping and "amount" in column_mapping else (
        "Amount", "Net Amount", "Total", "Value", "Transaction Amount",
    )

    # Import lazily because document ingestion also uses the guided import service.
    from app.services.ingestion.extractors import deposit_csv_amount, detect_deposit_bank

    if preset_id == "generic_csv" and not column_mapping:
        preset_id = detect_deposit_bank("", text) or preset_id
    deposit_bank = preset_id in ("sofi", "marcus") and not column_mapping
    if deposit_bank:
        date_cols = ("Date Posted", "Posted Date", "Posting Date", "Effective Date", "Transaction Date", "Date", "Activity Date")
        desc_cols = ("Description", "Transaction Details", "Memo", *desc_cols[1:])

    # Scan for the transaction table header row (handles Schwab banner lines and Vanguard dual-table CSVs)
    raw_rows = list(csv.reader(io.StringIO(text)))
    header_idx: int | None = None
    date_col_set = {c.lower() for c in date_cols}
    for i, r in enumerate(raw_rows):
        if any(cell.strip().lower() in date_col_set for cell in r):
            header_idx = i
            break

    if header_idx is None:
        raise ApiError("PARSE_ERROR", "CSV file has no recognizable transaction header row.", status_code=422)

    headers = [h.strip() for h in raw_rows[header_idx]]
    dict_rows = [
        {headers[j]: (r[j] if j < len(r) else "") for j in range(len(headers))}
        for r in raw_rows[header_idx + 1 :]
        if any(cell.strip() for cell in r)
    ]

    warnings: list[str] = []
    parsed: list[ParsedRow] = []
    ordinal_counts: dict[tuple[date, int, str], int] = defaultdict(int)

    for idx, row in enumerate(dict_rows, start=1):
        date_raw = _extract_col(row, date_cols)
        desc_raw = _extract_col(row, desc_cols)
        if not date_raw or not desc_raw:
            if not (date_raw is None and desc_raw and desc_raw.strip().lower() == "transactions total"):
                warnings.append(f"Row {idx}: skipped missing date or description")
            continue

        posted_dt = _parse_date_str(date_raw)

        amt_raw = _extract_col(row, amt_cols)
        if deposit_bank:
            amount_minor, reason = deposit_csv_amount(row, amt_raw)
            if amount_minor is None:
                warnings.append(f"Row {idx}: skipped {reason}")
                continue
        elif amt_raw is not None:
            amount_minor = _parse_amount_minor(amt_raw)
        else:
            debit_raw = _extract_col(row, ("Debit", "Withdrawal", "Outflow"))
            credit_raw = _extract_col(row, ("Credit", "Deposit", "Inflow"))
            if debit_raw:
                amount_minor = _parse_amount_minor(debit_raw, invert=True)
            elif credit_raw:
                amount_minor = _parse_amount_minor(credit_raw, invert=False)
            else:
                warnings.append(f"Row {idx}: skipped missing amount/debit/credit")
                continue

        # Normalize sign for credit card CSVs if preset is known or explicit Type column says Sale
        tx_type = _extract_col(row, ("Type", "Transaction Type"))
        if preset_id == "chase" and tx_type and tx_type.strip().lower() == "sale" and amount_minor > 0:
            amount_minor = -amount_minor

        clean_desc = sanitize_csv_text(desc_raw)
        norm_key = re.sub(r"\s+", " ", clean_desc.lower())
        ordinal_counts[(posted_dt, amount_minor, norm_key)] += 1
        ordinal = ordinal_counts[(posted_dt, amount_minor, norm_key)]

        ext_id = _extract_col(row, ("Reference", "Transaction ID", "ID", "FITID"))
        if deposit_bank and not ext_id:
            ext_id = _extract_col(row, ("Reference Number",))
        fp = compute_idempotency_fingerprint(account_id, posted_dt, amount_minor, clean_desc, ordinal)
        parsed.append(
            ParsedRow(
                posted_date=posted_dt,
                amount_minor=amount_minor,
                description_raw=clean_desc,
                merchant_normalized=clean_desc[:80],
                external_tx_id=ext_id.strip() if ext_id else None,
                idempotency_fingerprint=fp,
            )
        )

    return parsed, warnings


def _sgml_ofx_to_xml(raw_text: str) -> str:
    """Convert OFX 1.x SGML tags (including multiple inline unclosed tags) into well-formed XML safely."""
    idx = raw_text.find("<OFX>")
    if idx == -1:
        raise ApiError("PARSE_ERROR", "Missing <OFX> root tag in OFX/QFX file.", status_code=422)
    body = raw_text[idx:]
    # Strip any DOCTYPE/ENTITY declarations explicitly before defusedxml parses (SEC-09)
    if re.search(r"<!DOCTYPE|<!ENTITY", body, re.IGNORECASE):
        raise ApiError("PARSE_ERROR", "Disallowed XML DTD/ENTITY declaration in OFX file.", status_code=422)
    return re.sub(
        r"<([A-Za-z0-9_.-]+)>([^<\r\n]+)(?!\s*</\1>)",
        lambda m: f"<{m.group(1)}>{m.group(2).strip()}</{m.group(1)}>",
        body,
    )


def _parse_ofx_bytes(content: bytes, account_id: str) -> tuple[list[ParsedRow], list[str]]:
    try:
        raw_text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw_text = content.decode("latin-1")

    if re.search(r"<!DOCTYPE|<!ENTITY", raw_text, re.IGNORECASE):
        raise ApiError("PARSE_ERROR", "Disallowed XML DTD/ENTITY declaration in OFX file.", status_code=422)

    xml_text = raw_text[raw_text.find("<OFX>"):] if "<?xml" in raw_text.lower() or "</TRNAMT>" in raw_text else _sgml_ofx_to_xml(raw_text)
    try:
        root = DET.fromstring(xml_text)
    except Exception as exc:
        raise ApiError("PARSE_ERROR", f"Invalid OFX/QFX XML: {type(exc).__name__}", status_code=422)

    parsed: list[ParsedRow] = []
    warnings: list[str] = []
    ordinal_counts: dict[tuple[date, int, str], int] = defaultdict(int)

    for stmt_trn in root.findall(".//STMTTRN"):
        dt_el = stmt_trn.find("DTPOSTED")
        amt_el = stmt_trn.find("TRNAMT")
        name_el = stmt_trn.find("NAME")
        if name_el is None or not (name_el.text or "").strip():
            name_el = stmt_trn.find("MEMO")
        fitid_el = stmt_trn.find("FITID")
        if dt_el is None or amt_el is None or not (dt_el.text and amt_el.text):
            warnings.append("Skipped OFX STMTTRN missing DTPOSTED or TRNAMT")
            continue

        posted_dt = _parse_date_str(dt_el.text.strip())
        amount_minor = _parse_amount_minor(amt_el.text.strip())
        desc = sanitize_csv_text(name_el.text if name_el is not None and name_el.text else "OFX Transaction")
        fitid = fitid_el.text.strip() if fitid_el is not None and fitid_el.text else None

        norm_key = re.sub(r"\s+", " ", desc.lower())
        ordinal_counts[(posted_dt, amount_minor, norm_key)] += 1
        ordinal = ordinal_counts[(posted_dt, amount_minor, norm_key)]
        fp = compute_idempotency_fingerprint(account_id, posted_dt, amount_minor, desc, ordinal)
        parsed.append(
            ParsedRow(
                posted_date=posted_dt,
                amount_minor=amount_minor,
                description_raw=desc,
                merchant_normalized=desc[:80],
                external_tx_id=fitid,
                idempotency_fingerprint=fp,
            )
        )

    return parsed, warnings


class ImportPreviewStore:
    """In-memory preview cache scoped by (user_id, preview_token)."""

    def __init__(self) -> None:
        self._items: dict[str, dict] = {}

    def put(self, user_id: str, account_id: str, preset_id: str, rows: list[ParsedRow]) -> str:
        token = secrets.token_urlsafe(24)
        self._items[token] = {
            "user_id": user_id,
            "account_id": account_id,
            "preset_id": preset_id,
            "rows": rows,
        }
        return token

    def pop(self, user_id: str, token: str) -> dict:
        entry = self._items.get(token)
        if entry is None or entry["user_id"] != user_id:
            raise ApiError("NOT_FOUND", "Import preview token not found or expired.", status_code=404)
        return self._items.pop(token)

    def clear(self) -> None:
        self._items.clear()


def preview_import(
    db: Session,
    store: ImportPreviewStore,
    user_id: str,
    account: Account,
    preset_id: str,
    content: bytes,
    column_mapping_json: str | None = None,
) -> dict:
    column_mapping = json.loads(column_mapping_json) if column_mapping_json else None
    is_ofx = preset_id == "ofx_qfx" or b"<OFX>" in content[:2048].upper()

    if is_ofx:
        rows, warnings = _parse_ofx_bytes(content, account.id)
    else:
        csv_content = content
        if content.startswith(b"PK\x03\x04"):
            from app.services.xlsx_parser import xlsx_to_csv_bytes

            csv_content = xlsx_to_csv_bytes(content)
        rows, warnings = _parse_csv_bytes(csv_content, account.id, preset_id, column_mapping)

    seen_ext_ids = set(
        db.scalars(
            select(Transaction.external_tx_id).where(
                and_(Transaction.account_id == account.id, Transaction.external_tx_id.is_not(None))
            )
        )
    )
    existing_fps = set(
        db.scalars(select(Transaction.idempotency_fingerprint).where(Transaction.account_id == account.id))
    )

    new_count = 0
    duplicate_count = 0
    deposit_bank = preset_id in ("sofi", "marcus") or account.institution_id in ("sofi", "marcus")
    for r in rows:
        if (r.external_tx_id and r.external_tx_id in seen_ext_ids) or (r.idempotency_fingerprint in existing_fps):
            r.is_duplicate = True
            duplicate_count += 1
        else:
            new_count += 1
        if deposit_bank and r.external_tx_id:
            seen_ext_ids.add(r.external_tx_id)

    # Detect potential transfer candidates across visible household accounts only (SEC-25)
    other_txs = list(
        db.scalars(
            select(Transaction)
            .join(Account, Transaction.account_id == Account.id)
            .where(
                and_(
                    Account.household_id == account.household_id,
                    Account.is_suppressed.is_(False),
                    or_(Account.visibility == "household", Account.owner_user_id == user_id),
                    Transaction.account_id != account.id,
                    Transaction.transfer_pair_tx_id.is_(None),
                )
            )
        )
    )
    transfer_candidate_count = 0
    for r in rows:
        if r.is_duplicate:
            continue
        for o in other_txs:
            if o.amount_minor == -r.amount_minor and abs((o.posted_date - r.posted_date).days) <= 4:
                transfer_candidate_count += 1
                break

    preview_token = store.put(user_id=user_id, account_id=account.id, preset_id=preset_id, rows=rows)
    sample_rows = [
        {
            "posted_date": r.posted_date.isoformat(),
            "amount_minor": r.amount_minor,
            "description_raw": r.description_raw,
            "is_duplicate": r.is_duplicate,
        }
        for r in rows[:25]
    ]
    return {
        "preview_token": preview_token,
        "new_count": new_count,
        "duplicate_count": duplicate_count,
        "transfer_candidate_count": transfer_candidate_count,
        "warnings": warnings[:20],
        "sample_rows": sample_rows,
    }


def commit_import(db: Session, store: ImportPreviewStore, user_id: str, household_id: str, preview_token: str) -> dict:
    entry = store.pop(user_id, preview_token)
    account_id: str = entry["account_id"]
    preset_id: str = entry["preset_id"]
    rows: list[ParsedRow] = entry["rows"]

    batch = ImportBatch(
        household_id=household_id,
        owner_user_id=user_id,
        account_id=account_id,
        preset_id=preset_id,
    )
    db.add(batch)
    db.flush()

    inserted = 0
    skipped = 0
    for r in rows:
        if r.is_duplicate:
            skipped += 1
            continue
        db.add(
            Transaction(
                household_id=household_id,
                account_id=account_id,
                external_tx_id=r.external_tx_id,
                idempotency_fingerprint=r.idempotency_fingerprint,
                posted_date=r.posted_date,
                amount_minor=r.amount_minor,
                currency="USD",
                status="posted",
                merchant_raw=r.description_raw[:255],
                merchant_normalized=r.merchant_normalized,
                description_raw=r.description_raw,
                import_batch_id=batch.id,
            )
        )
        inserted += 1

    batch.inserted_count = inserted
    batch.skipped_duplicate_count = skipped
    db.commit()
    return {
        "batch_id": batch.id,
        "inserted_count": inserted,
        "skipped_duplicate_count": skipped,
    }


def undo_import_batch(db: Session, batch: ImportBatch) -> dict:
    res = db.execute(delete(Transaction).where(Transaction.import_batch_id == batch.id))
    reverted = res.rowcount or 0
    batch_id = batch.id
    db.delete(batch)
    db.commit()
    return {"batch_id": batch_id, "reverted_count": reverted}
