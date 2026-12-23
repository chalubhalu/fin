"""Paystub/W-2 PDF ingestion and Multi-State & All-Filers Tax Estimator router."""

from __future__ import annotations

from datetime import date
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, PaystubSnapshot, User
from app.db.repository import ViewerContext, validate_scope
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.pdf_parser import MAX_PDF_BYTES, parse_paystub_pdf
from app.services.rag_service import register_vault_document
from app.services.tax_service import compute_tax_estimate, get_or_create_tax_profile, simulate_tax_scenario
from app.services.tax_tables import (
    FILING_STATUS_LABELS,
    US_STATE_TAX_RULES,
    VALID_FILING_STATUSES,
    get_tax_jurisdictions_catalog,
)

router = APIRouter(prefix="/api/v1", tags=["tax"])


class TaxProfilePutRequest(BaseModel):
    tax_year: int = Field(default=2026, ge=2020, le=2035)
    filing_status: str = Field(default="mfj", max_length=16)
    state: str = Field(default="CA", max_length=8)
    dependents_count: int = Field(default=0, ge=0, le=20)
    other_income_minor: int = Field(default=0, ge=0)
    itemized_deductions_minor: int = Field(default=0, ge=0)
    prior_year_fed_tax_minor: int = Field(default=0, ge=0)
    prior_year_ca_tax_minor: int | None = Field(default=None, ge=0)
    prior_year_state_tax_minor: int | None = Field(default=None, ge=0)
    quarterly_payments_made_minor: int = Field(default=0, ge=0)
    qualified_dividends_minor: int = Field(default=0, ge=0)
    long_term_cap_gains_minor: int = Field(default=0)
    short_term_cap_gains_minor: int = Field(default=0)
    interest_income_minor: int = Field(default=0, ge=0)
    capital_loss_carryover_minor: int = Field(default=0, ge=0)
    mortgage_interest_minor: int = Field(default=0, ge=0)
    property_tax_minor: int = Field(default=0, ge=0)
    charitable_contributions_minor: int = Field(default=0, ge=0)

    @field_validator("filing_status")
    @classmethod
    def _validate_filing_status(cls, v: str) -> str:
        clean = (v or "").strip().lower()
        if clean not in VALID_FILING_STATUSES:
            raise ValueError(f"Unsupported filing_status: {v}")
        return clean

    @field_validator("state")
    @classmethod
    def _validate_state(cls, v: str) -> str:
        clean = (v or "").strip().upper()
        if clean not in US_STATE_TAX_RULES:
            raise ValueError(f"Unsupported state: {v}")
        return clean


class TaxScenarioRequest(BaseModel):
    tax_year: int = Field(default=2026, ge=2020, le=2035)
    scope: str = Field(default="household")
    delta_ordinary_income_minor: int = Field(default=0)
    delta_ltcg_minor: int = Field(default=0)
    delta_qualified_dividends_minor: int = Field(default=0)
    delta_pretax_401k_minor: int = Field(default=0)
    delta_pretax_hsa_minor: int = Field(default=0)
    delta_charitable_minor: int = Field(default=0)
    delta_roth_conversion_minor: int = Field(default=0)
    delta_withholding_minor: int = Field(default=0)


class PaystubIngestJson(BaseModel):
    partner_user_id: str | None = None
    tax_year: int = Field(default=2026, ge=2020, le=2035)
    source_type: Literal["paystub_pdf", "w2_pdf", "manual"] = "manual"
    employer_name: str | None = Field(default=None, max_length=160)
    pay_date: date = Field(default_factory=date.today)
    ytd_gross_minor: int = Field(default=0, ge=0)
    ytd_fed_withheld_minor: int = Field(default=0, ge=0)
    ytd_ca_withheld_minor: int = Field(default=0, ge=0)
    ytd_pretax_401k_minor: int = Field(default=0, ge=0)
    ytd_pretax_hsa_minor: int = Field(default=0, ge=0)
    ytd_529_minor: int = Field(default=0, ge=0)
    pay_periods_per_year: int = Field(default=24, ge=1, le=366)
    periods_elapsed: int = Field(default=1, ge=1, le=366)
    is_full_year_summary: bool = False
    total_hours_decimal: str | None = None
    ytd_regular_minor: int = Field(default=0, ge=0)
    ytd_bonus_minor: int = Field(default=0, ge=0)
    ytd_rsu_minor: int = Field(default=0, ge=0)
    ytd_hsa_er_seed_minor: int = Field(default=0, ge=0)
    ytd_imputed_minor: int = Field(default=0, ge=0)
    ytd_employer_401k_match_minor: int = Field(default=0, ge=0)
    ytd_aftertax_401k_minor: int = Field(default=0, ge=0)
    ytd_pretax_health_fsa_minor: int = Field(default=0, ge=0)
    ytd_rsu_offset_minor: int = Field(default=0, ge=0)
    ytd_medicare_withheld_minor: int = Field(default=0, ge=0)
    ytd_ss_withheld_minor: int = Field(default=0, ge=0)
    ytd_ca_vpdi_withheld_minor: int = Field(default=0, ge=0)
    breakdown: dict[str, Any] | None = None


def _profile_dto(p: Any) -> dict[str, Any]:
    rule = US_STATE_TAX_RULES.get(str(p.state or "CA").upper(), US_STATE_TAX_RULES["CA"])
    fs = str(p.filing_status or "mfj").lower()
    return {
        "tax_year": p.tax_year,
        "filing_status": fs,
        "filing_status_label": FILING_STATUS_LABELS.get(fs, fs.upper()),
        "state": rule.code,
        "state_name": rule.name,
        "state_agency": rule.agency,
        "dependents_count": p.dependents_count,
        "other_income_minor": p.other_income_minor,
        "itemized_deductions_minor": p.itemized_deductions_minor,
        "prior_year_fed_tax_minor": p.prior_year_fed_tax_minor,
        "prior_year_ca_tax_minor": p.prior_year_ca_tax_minor,
        "prior_year_state_tax_minor": p.prior_year_ca_tax_minor,
        "quarterly_payments_made_minor": p.quarterly_payments_made_minor,
        "qualified_dividends_minor": int(getattr(p, "qualified_dividends_minor", 0) or 0),
        "long_term_cap_gains_minor": int(getattr(p, "long_term_cap_gains_minor", 0) or 0),
        "short_term_cap_gains_minor": int(getattr(p, "short_term_cap_gains_minor", 0) or 0),
        "interest_income_minor": int(getattr(p, "interest_income_minor", 0) or 0),
        "capital_loss_carryover_minor": int(getattr(p, "capital_loss_carryover_minor", 0) or 0),
        "mortgage_interest_minor": int(getattr(p, "mortgage_interest_minor", 0) or 0),
        "property_tax_minor": int(getattr(p, "property_tax_minor", 0) or 0),
        "charitable_contributions_minor": int(getattr(p, "charitable_contributions_minor", 0) or 0),
    }


def _paystub_dto(s: PaystubSnapshot, partner_name: str | None = None) -> dict[str, Any]:
    bd = json.loads(s.breakdown_json) if s.breakdown_json else {"earnings_items": [], "deduction_items": [], "tax_items": []}
    p_name = (partner_name or "").strip() or "Partner"
    return {
        "id": s.id,
        "partner_user_id": s.partner_user_id,
        "partner_name": p_name,
        "partner_display_name": p_name,
        "tax_year": s.tax_year,
        "source_type": s.source_type,
        "employer_name": s.employer_name,
        "pay_date": s.pay_date.isoformat(),
        "is_full_year_summary": bool(s.is_full_year_summary),
        "total_hours_decimal": s.total_hours_decimal,
        "annualization_mode": "ytd_as_is" if s.is_full_year_summary else "annualize_regular",
        "ytd_gross_minor": s.ytd_gross_minor,
        "ytd_fed_withheld_minor": s.ytd_fed_withheld_minor,
        "ytd_ca_withheld_minor": s.ytd_ca_withheld_minor,
        "ytd_pretax_401k_minor": s.ytd_pretax_401k_minor,
        "ytd_pretax_hsa_minor": s.ytd_pretax_hsa_minor,
        "ytd_529_minor": s.ytd_529_minor,
        "ytd_regular_minor": s.ytd_regular_minor,
        "ytd_bonus_minor": s.ytd_bonus_minor,
        "ytd_rsu_minor": s.ytd_rsu_minor,
        "ytd_hsa_er_seed_minor": s.ytd_hsa_er_seed_minor,
        "ytd_imputed_minor": s.ytd_imputed_minor,
        "ytd_employer_401k_match_minor": s.ytd_employer_401k_match_minor,
        "ytd_aftertax_401k_minor": s.ytd_aftertax_401k_minor,
        "ytd_pretax_health_fsa_minor": s.ytd_pretax_health_fsa_minor,
        "ytd_rsu_offset_minor": s.ytd_rsu_offset_minor,
        "ytd_medicare_withheld_minor": s.ytd_medicare_withheld_minor,
        "ytd_ss_withheld_minor": s.ytd_ss_withheld_minor,
        "ytd_ca_vpdi_withheld_minor": s.ytd_ca_vpdi_withheld_minor,
        "pay_periods_per_year": s.pay_periods_per_year,
        "periods_elapsed": s.periods_elapsed,
        "breakdown": bd,
    }


@router.get("/tax/jurisdictions")
def get_tax_jurisdictions(
    _ctx: ViewerContext = Depends(get_viewer_context),
) -> dict[str, Any]:
    """Return all supported filing statuses and US states + DC + NONE."""
    return get_tax_jurisdictions_catalog()


@router.get("/tax/profile")
def get_tax_profile(
    tax_year: int = Query(default=2026),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prof = get_or_create_tax_profile(db, ctx.household_id, tax_year)
    return _profile_dto(prof)


@router.put("/tax/profile")
def put_tax_profile(
    payload: TaxProfilePutRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    prof = get_or_create_tax_profile(db, ctx.household_id, payload.tax_year)
    prof.filing_status = payload.filing_status
    prof.state = payload.state
    prof.dependents_count = payload.dependents_count
    prof.other_income_minor = payload.other_income_minor
    prof.itemized_deductions_minor = payload.itemized_deductions_minor
    prof.prior_year_fed_tax_minor = payload.prior_year_fed_tax_minor
    if payload.prior_year_state_tax_minor is not None:
        prof.prior_year_ca_tax_minor = payload.prior_year_state_tax_minor
    elif payload.prior_year_ca_tax_minor is not None:
        prof.prior_year_ca_tax_minor = payload.prior_year_ca_tax_minor
    prof.quarterly_payments_made_minor = payload.quarterly_payments_made_minor
    prof.qualified_dividends_minor = payload.qualified_dividends_minor
    prof.long_term_cap_gains_minor = payload.long_term_cap_gains_minor
    prof.short_term_cap_gains_minor = payload.short_term_cap_gains_minor
    prof.interest_income_minor = payload.interest_income_minor
    prof.capital_loss_carryover_minor = payload.capital_loss_carryover_minor
    prof.mortgage_interest_minor = payload.mortgage_interest_minor
    prof.property_tax_minor = payload.property_tax_minor
    prof.charitable_contributions_minor = payload.charitable_contributions_minor
    db.commit()
    db.refresh(prof)
    return _profile_dto(prof)


@router.post("/tax/scenario")
def post_tax_scenario(
    payload: TaxScenarioRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return simulate_tax_scenario(
        db,
        ctx,
        tax_year=payload.tax_year,
        scope=validate_scope(payload.scope),
        scenario_deltas=payload.model_dump(),
    )


@router.get("/tax/filed-returns")
def get_tax_filed_returns(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.services.tax_service import list_filed_tax_returns

    returns = list_filed_tax_returns(db, ctx, scope=validate_scope(scope))
    return {"years": [int(r["tax_year"]) for r in returns], "returns": returns}


@router.get("/tax/paystubs")
def get_tax_paystubs(
    tax_year: int = Query(default=2026),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == tax_year))
            .order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())
        )
    )
    user_names = {
        u.id: u.display_name
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }
    return {"paystubs": [_paystub_dto(s, partner_name=user_names.get(s.partner_user_id)) for s in stubs]}


@router.post("/tax/paystubs/preview")
async def post_tax_paystub_preview(
    request: Request,
    _ctx: ViewerContext = Depends(get_viewer_context),
) -> dict[str, Any]:
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        raise ApiError("VALIDATION_ERROR", "PDF file is required.", status_code=422)
    pdf_bytes = await upload.read(MAX_PDF_BYTES + 1)  # type: ignore[union-attr]
    return parse_paystub_pdf(pdf_bytes)


@router.post("/tax/paystubs/ingest", status_code=201)
async def post_tax_paystub_ingest(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    extracted_fields: list[str] = []
    matched_lines: list[dict[str, Any]] = []
    raw_line_count = 0
    warnings: list[str] = []

    pdf_bytes: bytes | None = None
    pdf_filename: str = "paystub.pdf"

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        upload = form.get("file")
        parsed_pdf: dict[str, Any] = {}
        source_type = str(form.get("source_type") or "paystub_pdf")
        if upload is not None and hasattr(upload, "read"):
            pdf_bytes = await upload.read(MAX_PDF_BYTES + 1)  # type: ignore[union-attr]
            pdf_filename = str(getattr(upload, "filename", None) or "paystub.pdf")
            parsed_pdf = parse_paystub_pdf(pdf_bytes)
            extracted_fields = list(parsed_pdf.get("extracted_fields", []))
            matched_lines = list(parsed_pdf.get("matched_lines", []))
            raw_line_count = int(parsed_pdf.get("raw_line_count", 0))
            warnings.extend(parsed_pdf.get("warnings", []))

        def _int_form(name: str, default: int) -> int:
            raw = form.get(name)
            if raw is not None and str(raw).strip() != "":
                return int(str(raw).strip())
            val = parsed_pdf.get(name)
            return int(val) if val is not None else default

        def _int_form_aliases(names: tuple[str, ...], default: int) -> int:
            for nm in names:
                raw = form.get(nm)
                if raw is not None and str(raw).strip() != "":
                    return int(str(raw).strip())
            for nm in names:
                val = parsed_pdf.get(nm)
                if val is not None:
                    return int(val)
            return default

        partner_id = str(form.get("partner_user_id") or ctx.user_id)
        pay_date_raw = form.get("pay_date") or parsed_pdf.get("pay_date")
        pay_dt = date.fromisoformat(str(pay_date_raw)) if pay_date_raw else date.today()
        employer = str(form.get("employer_name") or parsed_pdf.get("employer_name") or "") or None
        data = PaystubIngestJson(
            partner_user_id=partner_id,
            tax_year=_int_form("tax_year", parsed_pdf.get("tax_year") or pay_dt.year),
            source_type=source_type if source_type in ("paystub_pdf", "w2_pdf", "manual") else "paystub_pdf",  # type: ignore[arg-type]
            employer_name=employer,
            pay_date=pay_dt,
            ytd_gross_minor=_int_form("ytd_gross_minor", 0),
            ytd_fed_withheld_minor=_int_form("ytd_fed_withheld_minor", 0),
            ytd_ca_withheld_minor=_int_form("ytd_ca_withheld_minor", 0),
            ytd_pretax_401k_minor=_int_form_aliases(("ytd_pretax_401k_minor", "ytd_401k_minor"), 0),
            ytd_pretax_hsa_minor=_int_form_aliases(("ytd_pretax_hsa_minor", "ytd_hsa_minor"), 0),
            ytd_529_minor=_int_form("ytd_529_minor", 0),
            pay_periods_per_year=_int_form("pay_periods_per_year", 24),
            periods_elapsed=_int_form("periods_elapsed", 1),
            is_full_year_summary=bool(parsed_pdf.get("is_full_year_summary", False)),
            total_hours_decimal=parsed_pdf.get("total_hours_decimal"),
            ytd_regular_minor=_int_form("ytd_regular_minor", 0),
            ytd_bonus_minor=_int_form("ytd_bonus_minor", 0),
            ytd_rsu_minor=_int_form("ytd_rsu_minor", 0),
            ytd_hsa_er_seed_minor=_int_form("ytd_hsa_er_seed_minor", 0),
            ytd_imputed_minor=_int_form("ytd_imputed_minor", 0),
            ytd_employer_401k_match_minor=_int_form("ytd_employer_401k_match_minor", 0),
            ytd_aftertax_401k_minor=_int_form("ytd_aftertax_401k_minor", 0),
            ytd_pretax_health_fsa_minor=_int_form("ytd_pretax_health_fsa_minor", 0),
            ytd_rsu_offset_minor=_int_form("ytd_rsu_offset_minor", 0),
            ytd_medicare_withheld_minor=_int_form("ytd_medicare_withheld_minor", 0),
            ytd_ss_withheld_minor=_int_form("ytd_ss_withheld_minor", 0),
            ytd_ca_vpdi_withheld_minor=_int_form("ytd_ca_vpdi_withheld_minor", 0),
            breakdown=parsed_pdf.get("breakdown"),
        )
    else:
        body = await request.json()
        data = PaystubIngestJson.model_validate(body)

    partner_id = data.partner_user_id or ctx.user_id
    partner = db.scalar(
        select(User).where(and_(User.id == partner_id, User.household_id == ctx.household_id))
    )
    if partner is None:
        raise ApiError("NOT_FOUND", "Partner user not found in household.", status_code=404)

    stub = PaystubSnapshot(
        household_id=ctx.household_id,
        partner_user_id=partner.id,
        tax_year=data.tax_year,
        source_type=data.source_type,
        employer_name=data.employer_name,
        pay_date=data.pay_date,
        ytd_gross_minor=data.ytd_gross_minor,
        ytd_fed_withheld_minor=data.ytd_fed_withheld_minor,
        ytd_ca_withheld_minor=data.ytd_ca_withheld_minor,
        ytd_pretax_401k_minor=data.ytd_pretax_401k_minor,
        ytd_pretax_hsa_minor=data.ytd_pretax_hsa_minor,
        ytd_529_minor=data.ytd_529_minor,
        pay_periods_per_year=data.pay_periods_per_year,
        periods_elapsed=data.periods_elapsed,
        is_full_year_summary=data.is_full_year_summary,
        total_hours_decimal=data.total_hours_decimal,
        ytd_regular_minor=data.ytd_regular_minor,
        ytd_bonus_minor=data.ytd_bonus_minor,
        ytd_rsu_minor=data.ytd_rsu_minor,
        ytd_hsa_er_seed_minor=data.ytd_hsa_er_seed_minor,
        ytd_imputed_minor=data.ytd_imputed_minor,
        ytd_employer_401k_match_minor=data.ytd_employer_401k_match_minor,
        ytd_aftertax_401k_minor=data.ytd_aftertax_401k_minor,
        ytd_pretax_health_fsa_minor=data.ytd_pretax_health_fsa_minor,
        ytd_rsu_offset_minor=data.ytd_rsu_offset_minor,
        ytd_medicare_withheld_minor=data.ytd_medicare_withheld_minor,
        ytd_ss_withheld_minor=data.ytd_ss_withheld_minor,
        ytd_ca_vpdi_withheld_minor=data.ytd_ca_vpdi_withheld_minor,
        breakdown_json=json.dumps(data.breakdown) if data.breakdown else None,
    )
    db.add(stub)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="tax.paystub_ingest",
            target_type="paystub_snapshot",
            target_id=stub.id,
            metadata_json=f'{{"source_type":"{data.source_type}"}}',
        )
    )
    db.commit()
    db.refresh(stub)
    if pdf_bytes is not None:
        register_vault_document(
            db,
            ctx,
            filename=pdf_filename,
            content_bytes=pdf_bytes,
            category="paystubs_w2",
            title=f"{data.employer_name or 'Paystub'} {data.pay_date.isoformat()}",
            document_date=data.pay_date.isoformat(),
            series_key=f"{data.tax_year}-{data.employer_name or 'paystub'}",
            structured_summary={
                "ytd_gross_minor": data.ytd_gross_minor,
                "ytd_fed_withheld_minor": data.ytd_fed_withheld_minor,
                "ytd_ca_withheld_minor": data.ytd_ca_withheld_minor,
                "ytd_pretax_401k_minor": data.ytd_pretax_401k_minor,
                "ytd_pretax_hsa_minor": data.ytd_pretax_hsa_minor,
            },
        )
    return {
        "paystub": _paystub_dto(
            stub,
            partner_name=(db.get(User, stub.partner_user_id).display_name if db.get(User, stub.partner_user_id) else None),
        ),
        "extracted_fields": extracted_fields,
        "matched_lines": matched_lines,
        "raw_line_count": raw_line_count,
        "warnings": warnings,
    }


@router.delete("/tax/paystubs/{paystub_id}")
def delete_tax_paystub(
    paystub_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    stub = db.scalar(
        select(PaystubSnapshot).where(
            and_(PaystubSnapshot.id == paystub_id, PaystubSnapshot.household_id == ctx.household_id)
        )
    )
    if stub is None:
        raise ApiError("NOT_FOUND", "Paystub not found.", status_code=404)
    db.delete(stub)
    db.commit()
    return {"deleted": True}


@router.get("/tax/estimate")
def get_tax_estimate(
    tax_year: int = Query(default=2026),
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_tax_estimate(db, ctx, tax_year, scope=validate_scope(scope))
