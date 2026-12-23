"""Holistic Persistent Advisor Memory & Cross-Thread Learning Service (v3.24.0, 100% local SQLCipher)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import AdvisorMemory, AdvisorMessage, AdvisorThread, utc_now_iso
from app.db.repository import ViewerContext
from app.errors import ApiError

VALID_MEMORY_CATEGORIES: tuple[str, ...] = (
    "goal",
    "preference",
    "risk_tolerance",
    "tax_strategy",
    "career_income",
    "family",
    "decision",
    "fact",
)

VALID_MEMORY_SCOPES: tuple[str, ...] = ("household", "private")


def _normalize_category(category: str | None) -> str:
    c = (category or "fact").strip().lower()
    return c if c in VALID_MEMORY_CATEGORIES else "fact"


def _normalize_scope(scope: str | None) -> str:
    s = (scope or "household").strip().lower()
    return s if s in VALID_MEMORY_SCOPES else "household"


def _derive_memory_key(category: str, content: str) -> str:
    norm = re.sub(r"[^a-z0-9]+", "_", content.strip().lower()).strip("_")
    slug = norm[:64] if norm else "note"
    digest = hashlib.sha256(f"{category}:{norm}".encode()).hexdigest()[:10]
    return f"{category}:{slug}:{digest}"[:120]


def _memory_dto(m: AdvisorMemory) -> dict[str, Any]:
    return {
        "id": m.id,
        "category": m.category,
        "memory_key": m.memory_key,
        "content": m.content,
        "confidence": round(float(m.confidence), 2),
        "source_kind": m.source_kind,
        "source_thread_id": m.source_thread_id,
        "is_pinned": bool(m.is_pinned),
        "created_at": m.created_at,
        "updated_at": m.updated_at,
    }


def list_memories(
    db: Session,
    ctx: ViewerContext,
    scope: str = "household",
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    """List persistent Advisor memories visible to viewer, sorted pinned -> confidence -> updated_at."""
    conds = [AdvisorMemory.household_id == ctx.household_id]
    if not include_inactive:
        conds.append(AdvisorMemory.is_active.is_(True))
    eff_scope = (scope or "household").strip().lower()
    if eff_scope == "private":
        conds.append(and_(AdvisorMemory.scope == "private", AdvisorMemory.user_id == ctx.user_id))
    else:
        conds.append(
            or_(
                AdvisorMemory.scope == "household",
                and_(AdvisorMemory.scope == "private", AdvisorMemory.user_id == ctx.user_id),
            )
        )
    rows = list(
        db.scalars(
            select(AdvisorMemory)
            .where(*conds)
            .order_by(
                AdvisorMemory.is_pinned.desc(),
                AdvisorMemory.confidence.desc(),
                AdvisorMemory.updated_at.desc(),
            )
        )
    )
    return [_memory_dto(m) for m in rows]


def upsert_memory(
    db: Session,
    ctx: ViewerContext,
    *,
    category: str = "fact",
    content: str,
    memory_key: str | None = None,
    source_kind: str = "user_explicit",
    source_thread_id: str | None = None,
    confidence: float = 1.0,
    is_pinned: bool = False,
    scope: str = "household",
) -> dict[str, Any]:
    """Create or update a persistent memory deduplicated by (household_id, memory_key)."""
    clean_content = re.sub(r"\s+", " ", (content or "").strip())
    if not clean_content:
        raise ApiError("VALIDATION_ERROR", "Memory content cannot be empty.", status_code=422)
    clean_content = clean_content[:600]
    cat = _normalize_category(category)
    mem_scope = _normalize_scope(scope)
    key = (memory_key or "").strip()[:120] or _derive_memory_key(cat, clean_content)
    conf = max(0.1, min(1.0, float(confidence)))
    now_iso = utc_now_iso()

    existing = db.scalar(
        select(AdvisorMemory).where(
            AdvisorMemory.household_id == ctx.household_id,
            AdvisorMemory.memory_key == key,
        )
    )
    if existing is not None:
        if existing.scope == "private" and existing.user_id and existing.user_id != ctx.user_id:
            raise ApiError("FORBIDDEN", "Cannot overwrite another member's private memory.", status_code=403)
        existing.content = clean_content
        existing.category = cat
        existing.confidence = max(float(existing.confidence), conf)
        existing.source_kind = source_kind
        if source_thread_id:
            existing.source_thread_id = source_thread_id
        if is_pinned:
            existing.is_pinned = True
        existing.is_active = True
        existing.updated_at = now_iso
        existing.last_used_at = now_iso
        db.commit()
        db.refresh(existing)
        return _memory_dto(existing)

    mem = AdvisorMemory(
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        scope=mem_scope,
        category=cat,
        memory_key=key,
        content=clean_content,
        confidence=conf,
        source_kind=source_kind,
        source_thread_id=source_thread_id,
        is_pinned=bool(is_pinned),
        is_active=True,
        created_at=now_iso,
        updated_at=now_iso,
        last_used_at=now_iso,
    )
    db.add(mem)
    db.commit()
    db.refresh(mem)
    return _memory_dto(mem)


def _get_owned_memory_or_404(db: Session, ctx: ViewerContext, memory_id: str) -> AdvisorMemory:
    mem = db.scalar(
        select(AdvisorMemory).where(
            AdvisorMemory.id == memory_id,
            AdvisorMemory.household_id == ctx.household_id,
        )
    )
    if mem is None:
        raise ApiError("NOT_FOUND", "Advisor memory not found.", status_code=404)
    if mem.scope == "private" and mem.user_id and mem.user_id != ctx.user_id:
        raise ApiError("NOT_FOUND", "Advisor memory not found.", status_code=404)
    return mem


def update_memory(
    db: Session,
    ctx: ViewerContext,
    memory_id: str,
    *,
    content: str | None = None,
    category: str | None = None,
    is_pinned: bool | None = None,
) -> dict[str, Any]:
    mem = _get_owned_memory_or_404(db, ctx, memory_id)
    if content is not None:
        clean = re.sub(r"\s+", " ", content.strip())
        if not clean:
            raise ApiError("VALIDATION_ERROR", "Memory content cannot be empty.", status_code=422)
        mem.content = clean[:600]
    if category is not None:
        mem.category = _normalize_category(category)
    if is_pinned is not None:
        mem.is_pinned = bool(is_pinned)
    mem.updated_at = utc_now_iso()
    db.commit()
    db.refresh(mem)
    return _memory_dto(mem)


def delete_memory(db: Session, ctx: ViewerContext, memory_id: str) -> dict[str, Any]:
    mem = _get_owned_memory_or_404(db, ctx, memory_id)
    mem.is_active = False
    mem.updated_at = utc_now_iso()
    db.commit()
    return {"id": mem.id, "deleted": True}


# Deterministic zero-latency extraction rules: (regex, category, key_prefix, confidence, is_pinned)
_LEARN_PATTERNS: tuple[tuple[re.Pattern[str], str, str, float, bool], ...] = (
    (
        re.compile(r"\b(?:please\s+)?remember(?:\s+that)?\s+([^.!?\n]{8,240})", re.IGNORECASE),
        "preference",
        "explicit_remember",
        0.95,
        True,
    ),
    (
        re.compile(r"\b(?:always|never)\s+(?:recommend|assume|keep|factor|exclude|prioritize|use)\s+([^.!?\n]{5,200})", re.IGNORECASE),
        "preference",
        "rule_preference",
        0.90,
        False,
    ),
    (
        re.compile(r"\b(?:don'?t|do\s+not)\s+recommend\s+([^.!?\n]{5,200})", re.IGNORECASE),
        "preference",
        "avoid_recommendation",
        0.92,
        False,
    ),
    (
        re.compile(r"\b(?:i|we)\s+(?:strongly\s+)?prefer\s+(?:to\s+)?([^.!?\n]{6,200})", re.IGNORECASE),
        "preference",
        "user_preference",
        0.88,
        False,
    ),
    (
        re.compile(r"\b(?:my|our)\s+goal\s+is\s+(?:to\s+)?([^.!?\n]{6,220})", re.IGNORECASE),
        "goal",
        "stated_goal",
        0.92,
        False,
    ),
    (
        re.compile(r"\bwe\s+plan\s+to\s+([^.!?\n]{6,220})", re.IGNORECASE),
        "goal",
        "household_plan",
        0.88,
        False,
    ),
    (
        re.compile(r"\b(?:retire|retiring)\s+(?:at|by)\s+(?:age\s+)?(\d{2,4}[^.!?\n]{0,120})", re.IGNORECASE),
        "goal",
        "retirement_target",
        0.92,
        False,
    ),
    (
        re.compile(r"\brisk\s+tolerance\s+(?:is\s+)?([^.!?\n]{4,160})", re.IGNORECASE),
        "risk_tolerance",
        "risk_tolerance",
        0.90,
        False,
    ),
    (
        re.compile(r"\bkeep\s+(?:at\s+least\s+)?(\$[\d,]+(?:\.\d+)?[kKmM]?|\d+\s+months?)\s+in\s+(?:cash|emergency|hysa|liquid)[^.!?\n]{0,100}", re.IGNORECASE),
        "preference",
        "cash_buffer_rule",
        0.92,
        False,
    ),
    (
        re.compile(r"\bplanning\s+to\s+buy\s+([^.!?\n]{5,200})", re.IGNORECASE),
        "goal",
        "planned_purchase",
        0.88,
        False,
    ),
    (
        re.compile(r"\b(?:i|we)\s+(?:decided\s+to\s+|want\s+to\s+|always\s+)?(sell|hold)\s+(?:all\s+|my\s+|our\s+)?(?:rsu|rsus|vested\s+rsu|vested\s+stock)[^.!?\n]{0,140}", re.IGNORECASE),
        "decision",
        "rsu_vesting_policy",
        0.90,
        False,
    ),
)


def extract_and_learn_from_turn(
    db: Session,
    ctx: ViewerContext,
    *,
    thread_id: str,
    user_message: str,
    assistant_reply: str = "",
    scope: str = "household",
) -> list[dict[str, Any]]:
    """Deterministically extract & persist durable preferences/goals/decisions from a user turn. Never raises."""
    _ = assistant_reply
    learned: list[dict[str, Any]] = []
    text = (user_message or "").strip()
    if len(text) < 12:
        return learned
    # Skip pure questions that don't state a durable directive (unless explicit 'remember')
    low = text.lower()
    if text.endswith("?") and "remember" not in low and "my goal is" not in low and "i prefer" not in low and "we prefer" not in low:
        return learned

    mem_scope = "private" if scope == "mine" else "household"
    seen_keys: set[str] = set()
    try:
        for pat, cat, key_prefix, conf, pinned in _LEARN_PATTERNS:
            m = pat.search(text)
            if not m:
                continue
            snippet = re.sub(r"\s+", " ", m.group(0)).strip(" .,:;")
            if len(snippet) < 8:
                continue
            # Use stable semantic key for single-slot rules (e.g. retirement_target, cash_buffer_rule, risk_tolerance, rsu_vesting_policy)
            if key_prefix in ("retirement_target", "cash_buffer_rule", "risk_tolerance", "rsu_vesting_policy"):
                mkey = f"{cat}:{key_prefix}"
            else:
                mkey = _derive_memory_key(cat, snippet)
            if mkey in seen_keys:
                continue
            seen_keys.add(mkey)
            saved = upsert_memory(
                db,
                ctx,
                category=cat,
                content=snippet,
                memory_key=mkey,
                source_kind="conversation",
                source_thread_id=thread_id,
                confidence=conf,
                is_pinned=pinned,
                scope=mem_scope,
            )
            learned.append(saved)
    except Exception:
        return learned
    return learned


def build_holistic_memory_context(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: str = "household",
    exclude_thread_id: str | None = None,
) -> tuple[str, str, int]:
    """Build combined persistent memory + cross-thread conversation digest for Advisor SOURCES."""
    memories = list_memories(db, ctx, scope=scope, include_inactive=False)
    mem_lines: list[str] = []
    for m in memories[:15]:
        pin_tag = "[PINNED] " if m["is_pinned"] else ""
        mem_lines.append(f"{pin_tag}[{m['category']}] {m['content']}")

    # Cross-thread conversation digest: last 5 OTHER AdvisorThreads for this viewer/household
    thread_conds = [
        AdvisorThread.household_id == ctx.household_id,
        AdvisorThread.user_id == ctx.user_id,
    ]
    if exclude_thread_id:
        thread_conds.append(AdvisorThread.id != exclude_thread_id)
    other_threads = list(
        db.scalars(
            select(AdvisorThread)
            .where(*thread_conds)
            .order_by(AdvisorThread.updated_at.desc())
            .limit(5)
        )
    )
    thread_lines: list[str] = []
    if other_threads:
        t_ids = [t.id for t in other_threads]
        msgs = list(
            db.scalars(
                select(AdvisorMessage)
                .where(AdvisorMessage.thread_id.in_(t_ids))
                .order_by(AdvisorMessage.created_at.asc(), AdvisorMessage.id.asc())
            )
        )
        msgs_by_tid: dict[str, list[AdvisorMessage]] = {}
        for msg in msgs:
            msgs_by_tid.setdefault(msg.thread_id, []).append(msg)
        for t in other_threads:
            t_msgs = msgs_by_tid.get(t.id) or []
            if not t_msgs:
                continue
            first_u = next((x.content for x in t_msgs if x.role == "user"), "")
            last_a = next((x.content for x in reversed(t_msgs) if x.role == "assistant"), "")
            q_snip = re.sub(r"\s+", " ", first_u).strip()[:100]
            a_snip = re.sub(r"\s+", " ", last_a).strip()[:120]
            date_lbl = (t.updated_at or "")[:10]
            thread_lines.append(
                f"'{t.title}' ({date_lbl}): Q='{q_snip}'" + (f" -> Key takeaway='{a_snip}'" if a_snip else "")
            )

    if not mem_lines and not thread_lines:
        return "", "", 0

    parts: list[str] = []
    if mem_lines:
        parts.append("PERSISTENT MEMORY: " + " | ".join(mem_lines))
    if thread_lines:
        parts.append("PRIOR CONVERSATIONS: " + " ; ".join(thread_lines))
    detail = " || ".join(parts)
    snippet = f"{len(memories)} persistent memory item(s)" + (
        f", {len(thread_lines)} prior thread(s)" if thread_lines else ""
    )
    return snippet, detail, len(memories)
