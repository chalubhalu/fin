"""Document ingestion router (V36-BE-02, split from document_pipeline.py)."""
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


from app.services.ingestion.extractors import (
    _annualize_paystub_gross,
    _extract_csv_category_map,
    _extract_csv_holdings,
    _extract_investment_transactions,
    _extract_pdf_holdings,
    _extract_spending_report,
    _extract_text_paystub_fields,
    infer_account_from_document,
)
from app.services.ingestion.postprocess import (
    _ingest_extracted_txs,
    _match_owned_account,
    _resolve_partner,
    _upsert_cashflow_everyday_expenses,
    _upsert_cashflow_w2_income,
)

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

        from app.services.tax_service import get_or_create_tax_profile

        prof_curr = get_or_create_tax_profile(db, ctx.household_id, filing_year, commit=False)
        if itemized > 0 and prof_curr.itemized_deductions_minor == 0:
            prof_curr.itemized_deductions_minor = itemized

        next_yr = filing_year + 1
        prof_next = get_or_create_tax_profile(db, ctx.household_id, next_yr, commit=False)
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
