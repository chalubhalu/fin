"""Live market quotes refresh router ($0, zero dev keys)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.repository import ViewerContext
from app.security.auth import get_db, get_viewer_context
from app.services.market_data import refresh_portfolio_quotes

router = APIRouter(prefix="/api/v1", tags=["quotes"])


@router.post("/quotes/refresh")
async def post_quotes_refresh(
    request: Request,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict:
    fetcher = getattr(request.app.state, "quote_fetcher", None)
    result = refresh_portfolio_quotes(db, ctx, quote_fetcher=fetcher)
    await request.app.state.sse_broker.publish_to_user(
        ctx.user_id,
        "quotes.updated",
        {"updated_count": result["updated_count"], "as_of": result["as_of"]},
    )
    return result
