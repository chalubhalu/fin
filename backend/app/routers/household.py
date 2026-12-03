"""Household & Partner Onboarding router (v0.4)."""

from __future__ import annotations

import base64
import re
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from app.config import Settings, get_app_settings
from app.db.models import AuditLog, Household, HouseholdDependent, TaxProfile, User
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.security.crypto import KeyEnvelope
from app.services.tax_tables import VALID_FILING_STATUSES, US_STATE_TAX_RULES
from app.services.vault_service import enroll_household_member

router = APIRouter(prefix="/api/v1", tags=["household"])

MAX_AVATAR_BYTES = 512 * 1024  # 512 KB (SEC-10)
_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)


def validate_avatar_data_url(raw: str | None) -> str | None:
    """Validate PNG/JPEG/WebP avatar data URL strictly via magic bytes; reject SVG/HTML (SEC-10)."""
    if raw is None or raw.strip() == "":
        return None
    s = raw.strip()
    if "svg" in s[:80].lower() or "<svg" in s.lower():
        raise ApiError("VALIDATION_ERROR", "SVG avatars are disallowed for security.", status_code=422)
    m = _DATA_URL_RE.match(s)
    if not m:
        raise ApiError("VALIDATION_ERROR", "Avatar must be a base64 PNG, JPEG, or WebP data URL.", status_code=422)
    b64_part = re.sub(r"\s+", "", m.group(2))
    try:
        decoded = base64.b64decode(b64_part, validate=True)
    except Exception:
        raise ApiError("VALIDATION_ERROR", "Invalid base64 avatar payload.", status_code=422)
    if len(decoded) > MAX_AVATAR_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "Avatar image exceeds 512 KB limit.", status_code=413)

    if decoded.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png"
    elif decoded.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg"
    elif len(decoded) >= 12 and decoded[:4] == b"RIFF" and decoded[8:12] == b"WEBP":
        fmt = "webp"
    else:
        raise ApiError("VALIDATION_ERROR", "Avatar image bytes do not match PNG, JPEG, or WebP.", status_code=422)

    return f"data:image/{fmt};base64,{base64.b64encode(decoded).decode('ascii')}"


class MemberCreateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    passphrase: str = Field(min_length=10, max_length=256)
    role: Literal["partner"] = "partner"


class PartnerAgeInput(BaseModel):
    user_id: str
    birth_year: int = Field(ge=1900, le=2026)


class DependentInput(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    birth_year: int = Field(ge=1900, le=2026)
    relationship: Literal["child", "dependent"] = "child"


class DemographicsPutRequest(BaseModel):
    partner_ages: list[PartnerAgeInput] = Field(default_factory=list)
    dependents: list[DependentInput] = Field(default_factory=list)


class MemberProfilePatchRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900, le=2026)
    avatar_data_url: str | None = None
    avatar_color: str | None = Field(default=None, max_length=32)
    employment_status: Literal["employed", "self_employed", "business_owner", "retired", "student", "other"] | None = None
    employer_name: str | None = Field(default=None, max_length=160)
    job_title: str | None = Field(default=None, max_length=160)
    annual_compensation_minor: int | None = Field(default=None, ge=0)
    target_retirement_age: int | None = Field(default=None, ge=18, le=110)
    notes: str | None = Field(default=None, max_length=1000)


def _compute_demographics(db: Session, household_id: str) -> dict[str, Any]:
    current_year = date.today().year
    members = list(
        db.scalars(
            select(User)
            .where(User.household_id == household_id, User.disabled_at.is_(None))
            .order_by(User.created_at.asc())
        )
    )
    deps = list(
        db.scalars(
            select(HouseholdDependent)
            .where(HouseholdDependent.household_id == household_id)
            .order_by(HouseholdDependent.birth_year.asc(), HouseholdDependent.name.asc())
        )
    )
    return {
        "household_id": household_id,
        "partner_ages": [
            {
                "user_id": m.id,
                "display_name": m.display_name,
                "birth_year": m.birth_year,
                "age": (current_year - m.birth_year) if m.birth_year else None,
            }
            for m in members
        ],
        "dependents": [
            {
                "id": d.id,
                "name": d.name,
                "birth_year": d.birth_year,
                "age": max(0, current_year - d.birth_year),
                "relationship": d.relationship,
            }
            for d in deps
        ],
    }


def _member_dto(u: User) -> dict[str, Any]:
    current_year = date.today().year
    return {
        "id": u.id,
        "display_name": u.display_name,
        "email": u.email,
        "role": u.role,
        "birth_year": u.birth_year,
        "age": (current_year - u.birth_year) if u.birth_year else None,
        "avatar_data_url": u.avatar_data_url,
        "avatar_color": u.avatar_color,
        "employment_status": u.employment_status,
        "employer_name": u.employer_name,
        "job_title": u.job_title,
        "annual_compensation_minor": u.annual_compensation_minor,
        "target_retirement_age": u.target_retirement_age,
        "notes": u.notes,
        "created_at": u.created_at,
    }


@router.get("/household/summary")
def get_household_summary(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    household = db.scalar(select(Household).where(Household.id == ctx.household_id))
    if household is None:
        raise ApiError("NOT_FOUND", "Household not found.", status_code=404)
    members = list(
        db.scalars(
            select(User)
            .where(User.household_id == ctx.household_id, User.disabled_at.is_(None))
            .order_by(User.created_at.asc())
        )
    )
    return {
        "household": {
            "id": household.id,
            "name": household.name,
            "base_currency": household.base_currency,
            "default_filing_status": household.default_filing_status,
            "default_tax_state": household.default_tax_state,
        },
        "active_user_id": ctx.user_id,
        "members": [_member_dto(m) for m in members],
        "policy": {
            "default_visibility": "household",
            "joint_in_individual_views": "excluded",
        },
        "demographics": _compute_demographics(db, ctx.household_id),
    }


class HouseholdTaxDefaultsPatchRequest(BaseModel):
    default_filing_status: str | None = Field(default=None, max_length=16)
    default_tax_state: str | None = Field(default=None, max_length=8)
    sync_active_year: bool = True
    tax_year: int = Field(default=2026, ge=2020, le=2035)


@router.patch("/household/tax-defaults")
def patch_household_tax_defaults(
    payload: HouseholdTaxDefaultsPatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    household = db.scalar(select(Household).where(Household.id == ctx.household_id))
    if household is None:
        raise ApiError("NOT_FOUND", "Household not found.", status_code=404)

    if payload.default_filing_status is not None:
        fs = payload.default_filing_status.strip().lower()
        if fs not in VALID_FILING_STATUSES:
            raise ApiError("VALIDATION_ERROR", f"Unsupported filing status: {payload.default_filing_status}", status_code=422)
        household.default_filing_status = fs

    if payload.default_tax_state is not None:
        st = payload.default_tax_state.strip().upper()
        if st not in US_STATE_TAX_RULES:
            raise ApiError("VALIDATION_ERROR", f"Unsupported tax state: {payload.default_tax_state}", status_code=422)
        household.default_tax_state = st

    if payload.sync_active_year:
        prof = db.scalar(
            select(TaxProfile).where(
                and_(TaxProfile.household_id == ctx.household_id, TaxProfile.tax_year == payload.tax_year)
            )
        )
        if prof is not None:
            prof.filing_status = household.default_filing_status
            prof.state = household.default_tax_state

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="household.tax_defaults_update",
            target_type="household",
            target_id=ctx.household_id,
            metadata_json=(
                f'{{"default_filing_status":"{household.default_filing_status}",'
                f'"default_tax_state":"{household.default_tax_state}"}}'
            ),
        )
    )
    db.commit()
    db.refresh(household)
    return {
        "household": {
            "id": household.id,
            "name": household.name,
            "base_currency": household.base_currency,
            "default_filing_status": household.default_filing_status,
            "default_tax_state": household.default_tax_state,
        }
    }


@router.get("/household/demographics")
def get_household_demographics(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _compute_demographics(db, ctx.household_id)


@router.put("/household/demographics")
def put_household_demographics(
    payload: DemographicsPutRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    for pa in payload.partner_ages:
        user = db.scalar(
            select(User).where(and_(User.id == pa.user_id, User.household_id == ctx.household_id))
        )
        if user is None:
            raise ApiError("NOT_FOUND", "Household member not found.", status_code=404)
        user.birth_year = pa.birth_year

    db.execute(delete(HouseholdDependent).where(HouseholdDependent.household_id == ctx.household_id))
    for dep in payload.dependents:
        db.add(
            HouseholdDependent(
                household_id=ctx.household_id,
                name=dep.name.strip(),
                birth_year=dep.birth_year,
                relationship=dep.relationship,
            )
        )

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="household.demographics_update",
            target_type="household",
            target_id=ctx.household_id,
            metadata_json=f'{{"dependents_count":{len(payload.dependents)}}}',
        )
    )
    db.commit()
    return _compute_demographics(db, ctx.household_id)


@router.patch("/household/members/{user_id}/profile")
def patch_member_profile(
    user_id: str,
    payload: MemberProfilePatchRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """Strictly self-edit member profile endpoint (SEC-26) with vault.key.json sync."""
    target = db.scalar(select(User).where(and_(User.id == user_id, User.household_id == ctx.household_id)))
    if target is None:
        raise ApiError("NOT_FOUND", "Household member not found.", status_code=404)
    if target.id != ctx.user_id:
        raise ApiError("FORBIDDEN", "You can only update your own member profile.", status_code=403)

    fields_set = payload.model_fields_set
    if "display_name" in fields_set and payload.display_name is not None:
        target.display_name = payload.display_name.strip()
    if "birth_year" in fields_set:
        target.birth_year = payload.birth_year
    if "avatar_data_url" in fields_set:
        target.avatar_data_url = validate_avatar_data_url(payload.avatar_data_url)
    if "avatar_color" in fields_set:
        target.avatar_color = payload.avatar_color.strip() if payload.avatar_color else None
    if "employment_status" in fields_set:
        target.employment_status = payload.employment_status
    if "employer_name" in fields_set:
        target.employer_name = payload.employer_name.strip() if payload.employer_name else None
    if "job_title" in fields_set:
        target.job_title = payload.job_title.strip() if payload.job_title else None
    if "annual_compensation_minor" in fields_set:
        target.annual_compensation_minor = payload.annual_compensation_minor
    if "target_retirement_age" in fields_set:
        target.target_retirement_age = payload.target_retirement_age
    if "notes" in fields_set:
        target.notes = payload.notes.strip() if payload.notes else None

    envelope = KeyEnvelope.load(settings.key_envelope_path)
    if envelope.sync_user_metadata(target.id, target.display_name, target.role, target.avatar_color):
        envelope.save(settings.key_envelope_path)

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="household.profile_update",
            target_type="user",
            target_id=target.id,
            metadata_json="{}",
        )
    )
    db.commit()
    db.refresh(target)
    return {"member": _member_dto(target)}


@router.post("/household/members", status_code=201)
def post_household_member(
    payload: MemberCreateRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    runtime = request.app.state.vault_runtime
    if not runtime.is_unlocked or runtime.dek is None:
        raise ApiError("VAULT_LOCKED", "Vault is locked.", status_code=401)
    actor = db.scalar(select(User).where(User.id == ctx.user_id))
    if actor is None:
        raise ApiError("UNAUTHORIZED", "Active user not found.", status_code=401)
    if actor.role != "owner":
        raise ApiError("FORBIDDEN", "Only household owner can enroll new partners.", status_code=403)

    member = enroll_household_member(
        db=db,
        settings=settings,
        dek=bytes(runtime.dek),
        household_id=ctx.household_id,
        actor_user_id=ctx.user_id,
        display_name=payload.display_name,
        email=payload.email,
        passphrase=payload.passphrase,
        role=payload.role,
    )
    return {"member": _member_dto(member)}
