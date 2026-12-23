"""Proactive Vault Intelligence & Document Gap Detection (v3.18.0)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import PaystubSnapshot, User, VaultDocument
from app.db.repository import ScopeType, ViewerContext
from app.services.rag_documents import _scoped_documents_stmt

_STATEMENT_CATEGORIES = {"paystubs_w2", "tax_returns", "bank_credit_statements", "portfolio_statements"}
_IMAGE_OR_PDF_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".tiff", ".bmp"}


def _safe_summary(doc: VaultDocument) -> dict[str, Any]:
    if not doc.structured_summary_json:
        return {}
    try:
        obj = json.loads(doc.structured_summary_json)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def compute_vault_insights(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
) -> dict[str, Any]:
    """Scan visible Vault documents & paystubs to surface proactive gaps and Advisor-ready takeaways."""
    docs = list(
        db.scalars(
            _scoped_documents_stmt(ctx, scope).order_by(
                VaultDocument.document_date.desc(),
                VaultDocument.version_number.desc(),
                VaultDocument.created_at.desc(),
            )
        )
    )
    by_category = Counter(d.category for d in docs)
    ocr_docs: list[VaultDocument] = []
    unrouted_docs: list[VaultDocument] = []
    empty_visual_docs: list[VaultDocument] = []

    from app.services.rag_documents import is_estate_or_legal_document

    for d in docs:
        summ = _safe_summary(d)
        if summ.get("ocr_applied"):
            ocr_docs.append(d)
        pipeline = summ.get("_pipeline") if isinstance(summ.get("_pipeline"), dict) else {}
        routed = pipeline.get("routed_targets") or ["rag"]
        if (
            d.category in _STATEMENT_CATEGORIES
            and d.category != "other"
            and not is_estate_or_legal_document(d.filename, d.title)
            and (not routed or routed == ["rag"])
        ):
            unrouted_docs.append(d)
        if (d.file_ext or "").lower() in _IMAGE_OR_PDF_EXTS and int(d.raw_text_char_count or 0) == 0:
            empty_visual_docs.append(d)

    insights: list[dict[str, Any]] = []
    today = date.today()
    cur_year = today.year
    prior_year = cur_year - 1

    # 1. Missing current/prior-year paystub/W-2 coverage for active household members
    member_cond = and_(User.household_id == ctx.household_id, User.disabled_at.is_(None))
    if scope == "mine":
        member_cond = and_(member_cond, User.id == ctx.user_id)
    elif scope == "partner":
        member_cond = and_(member_cond, User.id != ctx.user_id)
    members = list(db.scalars(select(User).where(member_cond)))

    stubs = list(
        db.scalars(
            select(PaystubSnapshot).where(
                and_(
                    PaystubSnapshot.household_id == ctx.household_id,
                    PaystubSnapshot.tax_year.in_((cur_year, prior_year)),
                )
            )
        )
    )
    covered_partner_ids = {s.partner_user_id for s in stubs}
    missing_members = [m for m in members if m.id not in covered_partner_ids]
    if missing_members:
        names = ", ".join(m.display_name for m in missing_members)
        insights.append(
            {
                "id": "vault-missing-paystub",
                "severity": "warn",
                "title": f"Missing {cur_year}/{prior_year} paystub or W-2",
                "detail": f"No recent YTD paystub or W-2 on file for {names}. Upload one to keep Taxes and Cashflow accurate.",
                "action_label": "Upload Paystub",
                "action_kind": "upload",
                "document_id": None,
                "advisor_prompt": None,
            }
        )

    # 2. Missing prior-year filed tax return (1040) when paystubs exist
    has_prior_return = any(
        d.category == "tax_returns"
        and (
            str(prior_year) in (d.title or "")
            or str(prior_year) in (d.filename or "")
            or str(prior_year) in (d.document_date or "")
            or int((_safe_summary(d).get("tax_packet") or {}).get("tax_year") or 0) == prior_year
        )
        for d in docs
    )
    if stubs and not has_prior_return:
        insights.append(
            {
                "id": "vault-missing-prior-return",
                "severity": "info",
                "title": f"No {prior_year} filed tax return on file",
                "detail": f"Adding your {prior_year} Form 1040 calibrates prior-year safe harbor and state tax comparisons.",
                "action_label": "Ask Advisor",
                "action_kind": "ask_advisor",
                "document_id": None,
                "advisor_prompt": f"What tax documents from {prior_year} should I upload to Fin to calibrate my {cur_year} safe harbor?",
            }
        )

    # 3. Stale latest paystub or statement (> 60 days old)
    dated_stmts: list[tuple[date, VaultDocument]] = []
    for d in docs:
        if d.category in ("paystubs_w2", "portfolio_statements", "bank_credit_statements") and d.document_date:
            try:
                dated_stmts.append((date.fromisoformat(d.document_date[:10]), d))
            except ValueError:
                continue
    if dated_stmts:
        latest_dt, latest_doc = max(dated_stmts, key=lambda pair: pair[0])
        age_days = (today - latest_dt).days
        if age_days > 60:
            insights.append(
                {
                    "id": "vault-stale-statement",
                    "severity": "warn",
                    "title": f"Latest statement is {age_days} days old",
                    "detail": f"'{latest_doc.title}' ({latest_doc.document_date}) is your most recent financial statement in Vault.",
                    "action_label": "Ask Advisor",
                    "action_kind": "ask_advisor",
                    "document_id": latest_doc.id,
                    "advisor_prompt": f"Review my latest statement '{latest_doc.title}' ({latest_doc.document_date}) and tell me what needs updating.",
                }
            )

    # 4. Unrouted statements in Vault
    if unrouted_docs:
        first_unrouted = unrouted_docs[0]
        cnt = len(unrouted_docs)
        insights.append(
            {
                "id": "vault-unrouted-statements",
                "severity": "warn",
                "title": f"{cnt} statement{'s' if cnt != 1 else ''} not yet linked to ledgers",
                "detail": f"'{first_unrouted.title}' is indexed for search but hasn't synced balances or transactions yet.",
                "action_label": "Open Document",
                "action_kind": "open_document",
                "document_id": first_unrouted.id,
                "advisor_prompt": None,
            }
        )

    # 5. OCR-indexed documents ready for Advisor review (or 0-char image/PDF)
    if ocr_docs:
        first_ocr = ocr_docs[0]
        insights.append(
            {
                "id": "vault-ocr-ready",
                "severity": "info",
                "title": f"{len(ocr_docs)} OCR-indexed document{'s' if len(ocr_docs) != 1 else ''} ready for Advisor",
                "detail": f"Local on-device OCR extracted searchable text from '{first_ocr.title}'.",
                "action_label": "Ask Advisor",
                "action_kind": "ask_advisor",
                "document_id": first_ocr.id,
                "advisor_prompt": f"Analyze my OCR-indexed vault document \"{first_ocr.title}\" ({first_ocr.document_date}) and summarize key figures.",
            }
        )
    elif empty_visual_docs:
        first_empty = empty_visual_docs[0]
        insights.append(
            {
                "id": "vault-unindexed-visual",
                "severity": "info",
                "title": f"{len(empty_visual_docs)} scanned file{'s' if len(empty_visual_docs) != 1 else ''} with no extracted text",
                "detail": f"'{first_empty.title}' has 0 indexed characters. Add a note or re-upload a clearer scan for Advisor search.",
                "action_label": "Open Document",
                "action_kind": "open_document",
                "document_id": first_empty.id,
                "advisor_prompt": None,
            }
        )

    return {
        "summary": {
            "total_docs": len(docs),
            "by_category": dict(by_category),
            "ocr_count": len(ocr_docs),
            "unrouted_count": len(unrouted_docs),
        },
        "insights": insights,
    }
