"""Portfolio summary, holdings, and capital-inflows vs. organic-growth endpoints."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, PortfolioStatement
from app.db.repository import ViewerContext, get_account_split_bps, get_owned_account_or_404, scoped_accounts_stmt, validate_scope
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.pdf_parser import MAX_PDF_BYTES, extract_pdf_text, extract_statement_fields
from app.services.portfolio_math import (
    attribute_minor,
    compute_portfolio,
    compute_portfolio_performance,
    compute_portfolio_quant_analytics,
)
from app.services.rag_service import register_vault_document

router = APIRouter(prefix="/api/v1", tags=["portfolio"])


class PortfolioDocumentIngestJson(BaseModel):
    account_id: str
    period_start: date
    period_end: date
    beginning_value_minor: int = Field(ge=0)
    ending_value_minor: int = Field(ge=0)
    net_contributions_minor: int = 0
    dividends_minor: int = Field(default=0, ge=0)


def _statement_dto(s: PortfolioStatement, account_name: str = "") -> dict[str, Any]:
    return {
        "id": s.id,
        "account_id": s.account_id,
        "account_name": account_name,
        "period_start": s.period_start.isoformat(),
        "period_end": s.period_end.isoformat(),
        "beginning_value_minor": s.beginning_value_minor,
        "ending_value_minor": s.ending_value_minor,
        "net_contributions_minor": s.net_contributions_minor,
        "dividends_minor": s.dividends_minor,
        "organic_growth_minor": s.organic_growth_minor,
        "growth_bps": s.growth_bps,
        "source_type": s.source_type,
    }


@router.get("/portfolio/summary")
def get_portfolio_summary(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    summary, _holdings = compute_portfolio(db, ctx, valid_scope)
    return summary


@router.get("/portfolio/holdings")
def get_portfolio_holdings(
    scope: str = Query(default="household"),
    account_id: str | None = Query(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    _summary, holdings = compute_portfolio(db, ctx, valid_scope, account_id=account_id)
    return {"holdings": holdings}


@router.get("/portfolio/performance")
def get_portfolio_performance(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    return compute_portfolio_performance(db, ctx, valid_scope)


@router.get("/portfolio/analytics")
def get_portfolio_analytics(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    return compute_portfolio_quant_analytics(db, ctx, valid_scope)


@router.post("/portfolio/backfill-history")
def post_portfolio_backfill_history(
    request: Request,
    years: int = Query(default=5, ge=1, le=10),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    from app.services.market_data import backfill_portfolio_history

    fetcher = getattr(request.app.state, "history_fetcher", None)
    return backfill_portfolio_history(db, ctx, years=years, history_fetcher=fetcher)


@router.post("/portfolio/documents/ingest", status_code=201)
async def post_portfolio_document_ingest(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    warnings: list[str] = []
    parsed_pdf: dict[str, Any] = {}
    source_type = "manual"
    uploaded_bytes: bytes | None = None
    uploaded_filename: str = "portfolio_statement.pdf"
    extracted_text: str | None = None

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            raw_bytes = await upload.read(MAX_PDF_BYTES + 1)  # type: ignore[union-attr]
            uploaded_bytes = raw_bytes
            uploaded_filename = str(getattr(upload, "filename", None) or "portfolio_statement.pdf")
            if raw_bytes.startswith(b"%PDF-") or uploaded_filename.lower().endswith(".pdf"):
                text = extract_pdf_text(raw_bytes)
                extracted_text = text
                parsed_pdf, found = extract_statement_fields(text)
                source_type = "pdf"
                if not found:
                    warnings.append("No statement totals matched automatically in PDF; manual values used.")
            else:
                source_type = "csv"

        def _int_form(name: str, default: int) -> int:
            raw = form.get(name)
            if raw is not None and str(raw).strip() != "":
                return int(str(raw).strip())
            return int(parsed_pdf.get(name, default))

        account_id = str(form.get("account_id") or "")
        if not account_id:
            raise ApiError("VALIDATION_ERROR", "account_id is required.", status_code=422)
        p_start = date.fromisoformat(str(form.get("period_start") or date.today().replace(day=1).isoformat()))
        p_end = date.fromisoformat(str(form.get("period_end") or date.today().isoformat()))
        data = PortfolioDocumentIngestJson(
            account_id=account_id,
            period_start=p_start,
            period_end=p_end,
            beginning_value_minor=_int_form("beginning_value_minor", 0),
            ending_value_minor=_int_form("ending_value_minor", 0),
            net_contributions_minor=_int_form("net_contributions_minor", 0),
            dividends_minor=_int_form("dividends_minor", 0),
        )
    else:
        body = await request.json()
        data = PortfolioDocumentIngestJson.model_validate(body)

    acc = get_owned_account_or_404(db, ctx, data.account_id)
    organic_growth = data.ending_value_minor - data.beginning_value_minor - data.net_contributions_minor
    denom = max(Decimal("1"), Decimal(data.beginning_value_minor) + Decimal(data.net_contributions_minor) / Decimal("2"))
    growth_bps = int((Decimal(organic_growth) * Decimal("10000") / denom).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    stmt = PortfolioStatement(
        household_id=ctx.household_id,
        account_id=acc.id,
        period_start=data.period_start,
        period_end=data.period_end,
        beginning_value_minor=data.beginning_value_minor,
        ending_value_minor=data.ending_value_minor,
        net_contributions_minor=data.net_contributions_minor,
        dividends_minor=data.dividends_minor,
        organic_growth_minor=organic_growth,
        growth_bps=growth_bps,
        source_type=source_type,
    )
    db.add(stmt)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="portfolio.document_ingest",
            target_type="portfolio_statement",
            target_id=stmt.id,
            metadata_json=f'{{"account_id":"{acc.id}","source_type":"{source_type}"}}',
        )
    )
    db.commit()
    db.refresh(stmt)
    if uploaded_bytes is not None:
        register_vault_document(
            db,
            ctx,
            filename=uploaded_filename,
            content_bytes=uploaded_bytes,
            category="portfolio_statements",
            title=f"{acc.name} Statement {data.period_end.isoformat()}",
            document_date=data.period_end.isoformat(),
            series_key=f"{acc.id}-portfolio-statement",
            visibility=acc.visibility or "household",
            structured_summary={
                "period_start": data.period_start.isoformat(),
                "period_end": data.period_end.isoformat(),
                "beginning_value_minor": data.beginning_value_minor,
                "ending_value_minor": data.ending_value_minor,
                "net_contributions_minor": data.net_contributions_minor,
                "dividends_minor": data.dividends_minor,
                "organic_growth_minor": organic_growth,
            },
            raw_text=extracted_text,
        )
    return {"statement": _statement_dto(stmt, acc.name), "warnings": warnings}


@router.get("/portfolio/growth-inflows")
def get_portfolio_growth_inflows(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, valid_scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())

    if not acc_ids:
        return {
            "scope": valid_scope,
            "total_beginning_value_minor": 0,
            "total_net_contributions_minor": 0,
            "total_organic_growth_minor": 0,
            "total_dividends_minor": 0,
            "total_ending_value_minor": 0,
            "weighted_growth_bps": 0,
            "statements": [],
        }

    stmts = list(
        db.scalars(
            select(PortfolioStatement)
            .where(PortfolioStatement.account_id.in_(acc_ids))
            .order_by(PortfolioStatement.period_end.desc(), PortfolioStatement.created_at.desc())
        )
    )

    tot_beg = 0
    tot_contrib = 0
    tot_growth = 0
    tot_div = 0
    tot_end = 0
    out_stmts = []

    # Group statements per account chronologically so multi-period statements for the same account
    # NEVER double-count beginning/ending portfolio values (earliest beg, latest end, summed flows).
    stmts_by_acc: dict[str, list[PortfolioStatement]] = {}
    for s in stmts:
        stmts_by_acc.setdefault(s.account_id, []).append(s)
        out_stmts.append(_statement_dto(s, acc_map[s.account_id].name))

    for aid, acc_stmts in stmts_by_acc.items():
        acc = acc_map[aid]
        split_bps = get_account_split_bps(db, acc, ctx.user_id, valid_scope)
        ordered = sorted(acc_stmts, key=lambda x: (x.period_end, x.created_at))
        acc_beg = attribute_minor(ordered[0].beginning_value_minor, split_bps)
        acc_end = attribute_minor(ordered[-1].ending_value_minor, split_bps)
        acc_contrib = sum(attribute_minor(x.net_contributions_minor, split_bps) for x in ordered)
        acc_div = sum(attribute_minor(x.dividends_minor, split_bps) for x in ordered)
        acc_growth = acc_end - acc_beg - acc_contrib
        tot_beg += acc_beg
        tot_contrib += acc_contrib
        tot_growth += acc_growth
        tot_div += acc_div
        tot_end += acc_end

    denom = max(Decimal("1"), Decimal(tot_beg) + Decimal(tot_contrib) / Decimal("2"))
    weighted_bps = int((Decimal(tot_growth) * Decimal("10000") / denom).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)) if stmts else 0

    result = {
        "scope": valid_scope,
        "total_beginning_value_minor": tot_beg,
        "total_net_contributions_minor": tot_contrib,
        "total_organic_growth_minor": tot_growth,
        "total_dividends_minor": tot_div,
        "total_ending_value_minor": tot_end,
        "weighted_growth_bps": weighted_bps,
        "statements": out_stmts,
    }
    from app.services.finance_invariants import log_invariant_violations, validate_historical_series_invariants

    log_invariant_violations("portfolio", validate_historical_series_invariants(growth_inflows=result))
    return result


@router.delete("/portfolio/statements/{statement_id}")
def delete_portfolio_statement(
    statement_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    import json

    stmt = db.get(PortfolioStatement, statement_id)
    if stmt is None or stmt.household_id != ctx.household_id:
        raise ApiError("NOT_FOUND", "Portfolio statement not found.", status_code=404)
    get_owned_account_or_404(db, ctx, stmt.account_id)
    db.delete(stmt)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="portfolio.statement_delete",
            target_type="portfolio_statement",
            target_id=statement_id,
            metadata_json=json.dumps({"account_id": stmt.account_id, "period_end": stmt.period_end.isoformat()}),
        )
    )
    db.commit()
    return {"deleted": True, "id": statement_id}
