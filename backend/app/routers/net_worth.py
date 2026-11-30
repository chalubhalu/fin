"""Net Worth summary, timeseries, historical wealth growth, and backfill snapshots router."""

from __future__ import annotations

import json
from datetime import date, datetime

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, HouseholdWealthSnapshot
from app.db.repository import ViewerContext, validate_scope
from app.errors import ApiError
from app.security.auth import get_db, get_viewer_context
from app.services.market_data import refresh_portfolio_quotes
from app.services.portfolio_math import (
    compute_net_worth_date_breakdown,
    compute_net_worth_history,
    compute_net_worth_summary,
    compute_net_worth_timeseries,
    compute_realtime_net_worth,
    invalidate_net_worth_history_cache,
    resolve_net_worth_anomaly,
)

router = APIRouter(prefix="/api/v1", tags=["net-worth"])

_VALID_RANGES = ("1D", "1W", "1M", "3M", "6M", "YTD", "1Y", "3Y", "5Y", "ALL")


class WealthSnapshotCreateRequest(BaseModel):
    snapshot_date: date
    assets_minor: int = Field(ge=0)
    liabilities_minor: int = Field(default=0, ge=0)
    note: str | None = Field(default=None, max_length=240)


class NetWorthSettingsPutRequest(BaseModel):
    wealth_start_date: date | None = None
    starting_net_worth_minor: int = 0


@router.get("/net-worth/summary")
def get_net_worth_summary(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    return compute_net_worth_summary(db, ctx, valid_scope)


@router.get("/net-worth/realtime")
def get_net_worth_realtime(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    return compute_realtime_net_worth(db, ctx, valid_scope)


class AnomalyResolveRequest(BaseModel):
    action: Literal["restore_prior", "accept_reported"]


@router.post("/net-worth/anomalies/{account_id}/resolve")
async def post_resolve_net_worth_anomaly(
    account_id: str,
    payload: AnomalyResolveRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    res = resolve_net_worth_anomaly(db, ctx, account_id, payload.action)
    invalidate_net_worth_history_cache(ctx.household_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["net-worth", "accounts", "overview", "checklist"]},
    )
    return res


@router.post("/net-worth/refresh-live")
async def post_net_worth_refresh_live(
    request: Request,
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    refresh_portfolio_quotes(db, ctx)
    invalidate_net_worth_history_cache(ctx.household_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["net_worth", "portfolio", "accounts"]},
    )
    return compute_realtime_net_worth(db, ctx, valid_scope)


class AnomalyResolveRequest(BaseModel):
    action: Literal["restore_prior", "accept_reported"]


@router.post("/net-worth/anomalies/{account_id}/resolve")
async def post_resolve_net_worth_anomaly(
    account_id: str,
    payload: AnomalyResolveRequest,
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    res = resolve_net_worth_anomaly(db, ctx, account_id, payload.action)
    invalidate_net_worth_history_cache(ctx.household_id)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "vault_updated",
        {"targets": ["net-worth", "accounts", "overview", "checklist"]},
    )
    return res


@router.get("/net-worth/timeseries")
def get_net_worth_timeseries(
    scope: str = Query(default="household"),
    range: str = Query(default="3M"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    if range not in _VALID_RANGES:
        raise ApiError("VALIDATION_ERROR", f"range must be one of {', '.join(_VALID_RANGES)}", status_code=422)
    return compute_net_worth_timeseries(db, ctx, valid_scope, range)


@router.get("/net-worth/history")
def get_net_worth_history(
    scope: str = Query(default="household"),
    range: str = Query(default="1Y"),
    include_projection: bool = Query(default=False),
    projection_years: int = Query(default=5, ge=1, le=30),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    if range not in _VALID_RANGES:
        raise ApiError("VALIDATION_ERROR", f"range must be one of {', '.join(_VALID_RANGES)}", status_code=422)
    return compute_net_worth_history(
        db,
        ctx,
        valid_scope,
        range,
        include_projection=include_projection,
        projection_years=projection_years,
    )


@router.get("/net-worth/breakdown")
def get_net_worth_breakdown(
    scope: str = Query(default="household"),
    raw_date: str = Query(..., alias="date"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    valid_scope = validate_scope(scope)
    try:
        target_date = date.fromisoformat(raw_date[:10])
        if "T" in raw_date:
            datetime.fromisoformat(raw_date)
    except ValueError as exc:
        raise ApiError("VALIDATION_ERROR", "Invalid date or timestamp format.", status_code=422) from exc
    target_timestamp = raw_date if "T" in raw_date else None
    return compute_net_worth_date_breakdown(db, ctx, valid_scope, target_date, target_timestamp=target_timestamp)


@router.put("/net-worth/settings")
def put_net_worth_settings(
    payload: NetWorthSettingsPutRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    from app.services.projection_service import get_or_create_projection_settings

    ps = get_or_create_projection_settings(db, ctx.household_id)
    ps.wealth_start_date = payload.wealth_start_date.isoformat() if payload.wealth_start_date else None
    ps.starting_net_worth_minor = payload.starting_net_worth_minor
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="net_worth.settings_update",
            target_type="projection_settings",
            target_id=ps.id,
            metadata_json=json.dumps(
                {
                    "wealth_start_date": ps.wealth_start_date,
                    "starting_net_worth_minor": ps.starting_net_worth_minor,
                }
            ),
        )
    )
    db.commit()
    db.refresh(ps)
    invalidate_net_worth_history_cache(ctx.household_id)
    return {
        "wealth_start_date": ps.wealth_start_date,
        "starting_net_worth_minor": ps.starting_net_worth_minor,
    }


@router.post("/net-worth/snapshots", status_code=201)
def post_net_worth_snapshot(
    payload: WealthSnapshotCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    nw_minor = payload.assets_minor - payload.liabilities_minor
    snap = db.scalar(
        select(HouseholdWealthSnapshot).where(
            and_(
                HouseholdWealthSnapshot.household_id == ctx.household_id,
                HouseholdWealthSnapshot.snapshot_date == payload.snapshot_date,
            )
        )
    )
    if snap is None:
        snap = HouseholdWealthSnapshot(
            household_id=ctx.household_id,
            snapshot_date=payload.snapshot_date,
            assets_minor=payload.assets_minor,
            liabilities_minor=payload.liabilities_minor,
            net_worth_minor=nw_minor,
            note=payload.note.strip() if payload.note else None,
        )
        db.add(snap)
        db.flush()
    else:
        snap.assets_minor = payload.assets_minor
        snap.liabilities_minor = payload.liabilities_minor
        snap.net_worth_minor = nw_minor
        snap.note = payload.note.strip() if payload.note else None

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="net_worth.snapshot_create",
            target_type="household_wealth_snapshot",
            target_id=snap.id,
            metadata_json=json.dumps({"snapshot_date": payload.snapshot_date.isoformat(), "net_worth_minor": nw_minor}),
        )
    )
    db.commit()
    db.refresh(snap)
    invalidate_net_worth_history_cache(ctx.household_id)
    return {
        "id": snap.id,
        "snapshot_date": snap.snapshot_date.isoformat(),
        "assets_minor": snap.assets_minor,
        "liabilities_minor": snap.liabilities_minor,
        "net_worth_minor": snap.net_worth_minor,
        "note": snap.note,
    }


@router.delete("/net-worth/snapshots/{snapshot_id}")
def delete_net_worth_snapshot(
    snapshot_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    snap = db.scalar(
        select(HouseholdWealthSnapshot).where(
            and_(
                HouseholdWealthSnapshot.id == snapshot_id,
                HouseholdWealthSnapshot.household_id == ctx.household_id,
            )
        )
    )
    if snap is None:
        raise ApiError("NOT_FOUND", "Wealth snapshot not found.", status_code=404)
    db.delete(snap)
    db.commit()
    invalidate_net_worth_history_cache(ctx.household_id)
    return {"deleted": True}
