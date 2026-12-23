"""Strictly local-only, read-only 4-pillar financial advisor router (v0.8.0)."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AdvisorDismissal, AuditLog
from app.db.repository import ViewerContext, validate_scope
from app.security.auth import get_db, get_viewer_context
from app.services.advisor_chat_service import (
    create_thread,
    delete_thread,
    get_starter_prompts,
    get_thread_detail,
    list_threads,
    regenerate_latest_message,
    send_thread_message,
    update_thread,
)
from app.services.advisor_memory_service import (
    delete_memory,
    list_memories,
    update_memory,
    upsert_memory,
)
from app.services.advisor_service import generate_recommendations
from app.services.pending_actions_service import (
    create_custom_checklist_task,
    dismiss_pending_action,
    get_member_checklist,
    get_pending_actions,
    update_checklist_task_status,
)

router = APIRouter(prefix="/api/v1", tags=["advisor"])


@router.get("/advisor/recommendations")
def get_advisor_recommendations(
    scope: str = Query(default="household"),
    include_dismissed: bool = Query(default=False),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    return generate_recommendations(db, ctx, valid_scope, include_dismissed=include_dismissed)


@router.post("/advisor/recommendations/{rec_id}/dismiss")
def post_dismiss_recommendation(
    rec_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    existing = db.scalar(
        select(AdvisorDismissal).where(
            and_(
                AdvisorDismissal.household_id == ctx.household_id,
                AdvisorDismissal.user_id == ctx.user_id,
                AdvisorDismissal.rec_id == rec_id,
            )
        )
    )
    if existing is None:
        db.add(AdvisorDismissal(household_id=ctx.household_id, user_id=ctx.user_id, rec_id=rec_id))
        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="advisor.dismiss",
                target_type="advisor_recommendation",
                target_id=rec_id[:64],
                metadata_json="{}",
            )
        )
        db.commit()
    return {"id": rec_id, "dismissed": True}


class AdvisorThreadCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    scope: Literal["household", "mine", "partner"] = "household"
    context_preset: Literal["all", "portfolio", "tax", "cashflow", "retirement", "documents"] = "all"


class AdvisorThreadUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    scope: Literal["household", "mine", "partner"] | None = None
    context_preset: Literal["all", "portfolio", "tax", "cashflow", "retirement", "documents"] | None = None


class AdvisorMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    scope: Literal["household", "mine", "partner"] | None = None
    context_preset: Literal["all", "portfolio", "tax", "cashflow", "retirement", "documents"] | None = None
    edit_from_message_id: str | None = Field(default=None, max_length=64)


@router.get("/advisor/prompts")
def get_advisor_prompts(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_starter_prompts(db, ctx, scope=validate_scope(scope))


@router.get("/advisor/threads")
def get_advisor_threads(
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_threads(db, ctx)


@router.post("/advisor/threads", status_code=201)
def post_advisor_thread(
    payload: AdvisorThreadCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_thread(
        db,
        ctx,
        title=payload.title,
        scope=payload.scope,
        context_preset=payload.context_preset,
    )


@router.get("/advisor/threads/{thread_id}")
def get_advisor_thread_detail(
    thread_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_thread_detail(db, ctx, thread_id)


@router.patch("/advisor/threads/{thread_id}")
def patch_advisor_thread(
    thread_id: str,
    payload: AdvisorThreadUpdateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_thread(
        db,
        ctx,
        thread_id,
        title=payload.title,
        scope=payload.scope,
        context_preset=payload.context_preset,
    )


@router.delete("/advisor/threads/{thread_id}")
def delete_advisor_thread(
    thread_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_thread(db, ctx, thread_id)


@router.post("/advisor/threads/{thread_id}/messages")
def post_advisor_thread_message(
    thread_id: str,
    payload: AdvisorMessageCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return send_thread_message(
        db,
        ctx,
        thread_id,
        content=payload.content,
        scope=payload.scope,
        context_preset=payload.context_preset,
        edit_from_message_id=payload.edit_from_message_id,
    )


_SSE_KEEPALIVE_INTERVAL_SECONDS = 5.0


@router.post("/advisor/threads/{thread_id}/messages/stream")
def post_advisor_thread_message_stream(
    thread_id: str,
    payload: AdvisorMessageCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    import queue
    import threading
    from sqlalchemy.orm import sessionmaker
    from app.services.advisor_chat_service import (
        finalize_stream_turn,
        iter_llm_stream_deltas,
        prepare_stream_turn,
    )

    prep = prepare_stream_turn(
        db,
        ctx,
        thread_id,
        content=payload.content,
        scope=payload.scope,
        context_preset=payload.context_preset,
        edit_from_message_id=payload.edit_from_message_id,
    )
    engine = db.get_bind()
    worker_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    ev_q: queue.Queue[tuple[str, Any]] = queue.Queue()

    def _producer() -> None:
        stream_end_data: dict[str, Any] | None = None
        try:
            for ev_name, ev_data in iter_llm_stream_deltas(
                system_prompt=prep["system_prompt"],
                chat_history=prep["chat_history"],
            ):
                if ev_name == "stream_end":
                    stream_end_data = ev_data
                else:
                    ev_q.put((ev_name, ev_data))

            if stream_end_data is not None:
                with worker_session_factory() as worker_db:
                    fallback_delta, done_event = finalize_stream_turn(
                        worker_db,
                        ctx,
                        prep,
                        raw_chunks=stream_end_data["raw_chunks"],
                        model_used=stream_end_data["model_used"],
                        provider_used=stream_end_data["provider_used"],
                    )
                if fallback_delta is not None:
                    ev_q.put(fallback_delta)
                ev_q.put(done_event)
        except Exception as exc:
            ev_q.put(("error", {"message": f"Advisor error: {type(exc).__name__}"}))

    worker = threading.Thread(target=_producer, daemon=True)
    worker.start()

    def _event_gen():
        u_name, u_data = prep["user_event"]
        yield f"event: {u_name}\ndata: {json.dumps(u_data)}\n\n"
        s_name, s_data = prep["sources_event"]
        yield f"event: {s_name}\ndata: {json.dumps(s_data)}\n\n"

        while True:
            try:
                ev_name, ev_data = ev_q.get(timeout=_SSE_KEEPALIVE_INTERVAL_SECONDS)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            yield f"event: {ev_name}\ndata: {json.dumps(ev_data)}\n\n"
            if ev_name in ("done", "error"):
                return

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )


@router.post("/advisor/threads/{thread_id}/regenerate")
def post_advisor_thread_regenerate(
    thread_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return regenerate_latest_message(db, ctx, thread_id)


@router.get("/actions/pending")
def get_actions_pending(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_pending_actions(db, ctx, scope=validate_scope(scope))


@router.post("/actions/pending/{action_id}/dismiss")
def post_dismiss_pending_action(
    action_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return dismiss_pending_action(db, ctx, action_id)


class ChecklistStatusUpdateRequest(BaseModel):
    status: Literal["pending", "completed", "snoozed", "dismissed"]
    decision_value: str | None = Field(default=None, max_length=160)
    user_note: str | None = Field(default=None, max_length=1000)


class CustomChecklistCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    category: str = Field(default="general", max_length=40)
    task_type: Literal["verify", "input", "decision"] = "verify"
    owner_user_id: str | None = None
    due_date: str | None = Field(default=None, max_length=24)
    action_route: str | None = Field(default=None, max_length=120)


@router.get("/checklist")
def get_checklist_endpoint(
    member_id: str | None = Query(default=None),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_member_checklist(db, ctx, member_id=member_id)


@router.post("/checklist/{task_key}/status")
def post_checklist_status_endpoint(
    task_key: str,
    payload: ChecklistStatusUpdateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_checklist_task_status(
        db,
        ctx,
        task_key,
        status=payload.status,
        decision_value=payload.decision_value,
        user_note=payload.user_note,
    )


@router.post("/checklist/custom", status_code=201)
def post_checklist_custom_endpoint(
    payload: CustomChecklistCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return create_custom_checklist_task(db, ctx, **payload.model_dump())


class AdvisorMemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=600)
    category: Literal[
        "goal",
        "preference",
        "risk_tolerance",
        "tax_strategy",
        "career_income",
        "family",
        "decision",
        "fact",
    ] = "fact"
    is_pinned: bool = False
    scope: Literal["household", "private"] = "household"


class AdvisorMemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=600)
    category: Literal[
        "goal",
        "preference",
        "risk_tolerance",
        "tax_strategy",
        "career_income",
        "family",
        "decision",
        "fact",
    ] | None = None
    is_pinned: bool | None = None


@router.get("/advisor/memories")
def get_advisor_memories(
    scope: str = Query(default="household"),
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"memories": list_memories(db, ctx, scope=scope)}


@router.post("/advisor/memories", status_code=201)
def post_advisor_memory(
    payload: AdvisorMemoryCreateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return upsert_memory(
        db,
        ctx,
        category=payload.category,
        content=payload.content,
        source_kind="user_explicit",
        confidence=1.0,
        is_pinned=payload.is_pinned,
        scope=payload.scope,
    )


@router.patch("/advisor/memories/{memory_id}")
def patch_advisor_memory(
    memory_id: str,
    payload: AdvisorMemoryUpdateRequest,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return update_memory(
        db,
        ctx,
        memory_id,
        content=payload.content,
        category=payload.category,
        is_pinned=payload.is_pinned,
    )


@router.delete("/advisor/memories/{memory_id}")
def delete_advisor_memory(
    memory_id: str,
    ctx: ViewerContext = Depends(get_viewer_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return delete_memory(db, ctx, memory_id)
