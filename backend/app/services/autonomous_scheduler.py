"""FastAPI lifespan Autonomous Daemon: Market-Hours Quotes, Scheduled Plaid Sync & Watchdog Inbox (v2.29.0)."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from app.db.models import InstitutionConnection, User
from app.db.repository import ViewerContext

logger = logging.getLogger("fin.scheduler")

_ET_TZ = ZoneInfo("America/New_York")
_WATCHED_EXTS = frozenset({".pdf", ".xlsx", ".csv", ".ofx", ".qfx"})
_PLAID_INTERVAL_HOURS = 4
_NON_OAUTH_COOLDOWN_DAYS = 7


def is_us_market_open(now_utc: datetime | None = None) -> bool:
    """Return True during regular NYSE/NASDAQ trading hours (Mon-Fri 09:30-16:00 ET)."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    et = now.astimezone(_ET_TZ)
    if et.weekday() >= 5:
        return False
    local_t = et.time()
    return time(9, 30) <= local_t <= time(16, 0)


def is_plaid_connection_due(conn: InstitutionConnection, now_utc: datetime | None = None) -> bool:
    """Check if an active Plaid connection is due for incremental sync, respecting 7-day non-OAuth 2FA cooldown."""
    from app.services.plaid_service import NON_OAUTH_2FA_INSTITUTIONS

    if conn.connector_type != "plaid" or conn.status not in ("healthy", "active"):
        return False
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if not conn.last_synced_at:
        return True
    try:
        last_dt = datetime.fromisoformat(conn.last_synced_at.replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
    except Exception:
        return True
    inst = (conn.institution_id or "").lower()
    label = f"{conn.display_name or ''} {getattr(conn, 'custom_institution_name', None) or ''}".lower()
    if inst in NON_OAUTH_2FA_INSTITUTIONS or any(tok in label for tok in ("my529", "utah educational", "uesp")):
        return (now - last_dt) >= timedelta(days=_NON_OAUTH_COOLDOWN_DAYS)
    return (now - last_dt) >= timedelta(hours=_PLAID_INTERVAL_HOURS)


def _default_inbox_path() -> str:
    raw = os.environ.get("FIN_INBOX_DIR") or "~/FinInbox"
    return str(Path(raw).expanduser())


class _InboxWatchHandler(FileSystemEventHandler):
    def __init__(self, loop: asyncio.AbstractEventLoop, scheduler: AutonomousScheduler) -> None:
        super().__init__()
        self.loop = loop
        self.scheduler = scheduler

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        p = Path(str(event.src_path))
        if p.suffix.lower() not in _WATCHED_EXTS or p.name.startswith("."):
            return
        try:
            self.loop.call_soon_threadsafe(
                lambda: asyncio.create_task(self.scheduler.handle_inbox_file_detected(str(p)))
            )
        except Exception:
            pass


class AutonomousScheduler:
    """Background daemon active only when vault is unlocked; auto-pauses when locked."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.enabled: bool = not (
            os.environ.get("FIN_DISABLE_SCHEDULER") == "1" or "PYTEST_CURRENT_TEST" in os.environ
        )
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None
        self._observer: Observer | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.last_quote_sync_at: str | None = None
        self.last_plaid_sync_at: str | None = None
        self.last_inbox_event_at: str | None = None
        self.watched_inbox_path: str = _default_inbox_path()
        self._last_plaid_check_monotonic: float = 0.0

    def get_status(self) -> dict[str, Any]:
        runtime = getattr(self.app.state, "vault_runtime", None)
        unlocked = bool(runtime is not None and runtime.is_unlocked)
        if not self.enabled:
            state = "disabled"
        elif unlocked:
            state = "active"
        else:
            state = "paused_locked"
        return {
            "state": state,
            "enabled": self.enabled,
            "market_open": is_us_market_open(),
            "last_quote_sync_at": self.last_quote_sync_at,
            "last_plaid_sync_at": self.last_plaid_sync_at,
            "last_inbox_event_at": self.last_inbox_event_at,
            "watched_inbox_path": self.watched_inbox_path,
        }

    async def start(self) -> None:
        if not self.enabled:
            return
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        self._start_watchdog()
        self._task = asyncio.create_task(self._run_loop(), name="fin-autonomous-scheduler")

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=2.0)
            except Exception:
                pass
            self._observer = None

    def _start_watchdog(self) -> None:
        if self._loop is None:
            return
        inbox_p = Path(self.watched_inbox_path)
        if not inbox_p.is_dir():
            return
        try:
            obs = Observer()
            obs.schedule(_InboxWatchHandler(self._loop, self), str(inbox_p), recursive=False)
            obs.daemon = True
            obs.start()
            self._observer = obs
        except Exception as exc:
            logger.warning("watchdog_start_failed: %s", exc)

    async def _run_loop(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                await self.run_tick()
            except Exception as exc:
                logger.warning("scheduler_tick_error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=60.0)
            except asyncio.TimeoutError:
                continue

    async def run_tick(self) -> None:
        runtime = getattr(self.app.state, "vault_runtime", None)
        if runtime is None or not runtime.is_unlocked or runtime.engine is None:
            return

        if is_us_market_open():
            await asyncio.to_thread(self._refresh_quotes_sync)

        now_mono = asyncio.get_running_loop().time()
        if (now_mono - self._last_plaid_check_monotonic) >= 1800.0:
            self._last_plaid_check_monotonic = now_mono
            await asyncio.to_thread(self._sync_due_plaid_sync)

    def _refresh_quotes_sync(self) -> None:
        from app.services.market_data import refresh_portfolio_quotes

        runtime = self.app.state.vault_runtime
        if not runtime.is_unlocked or runtime.engine is None:
            return
        with Session(runtime.engine) as db:
            users = list(db.scalars(select(User)))
            if not users:
                return
            primary = users[0]
            ctx = ViewerContext(user_id=primary.id, household_id=primary.household_id, session_id="scheduler")
            res = refresh_portfolio_quotes(db, ctx, quote_fetcher=getattr(self.app.state, "quote_fetcher", None))
            self.last_quote_sync_at = datetime.now(timezone.utc).isoformat()
            if int(res.get("updated_count") or 0) > 0 and self._loop is not None:
                broker = self.app.state.sse_broker
                for u in users:
                    asyncio.run_coroutine_threadsafe(
                        broker.publish_to_user(u.id, "quotes_updated", {"updated_count": res["updated_count"]}),
                        self._loop,
                    )
                    asyncio.run_coroutine_threadsafe(
                        broker.publish_to_user(u.id, "net_worth_updated", {"source": "scheduler_quotes"}),
                        self._loop,
                    )

    def _sync_due_plaid_sync(self) -> None:
        from app.services.plaid_service import DefaultPlaidTransport, PlaidItemLoginRequired, sync_plaid_connection

        runtime = self.app.state.vault_runtime
        if not runtime.is_unlocked or runtime.engine is None or runtime.dek is None:
            return
        with Session(runtime.engine) as db:
            users = list(db.scalars(select(User)))
            if not users:
                return
            conns = list(db.scalars(select(InstitutionConnection).where(InstitutionConnection.connector_type == "plaid")))
            due = [c for c in conns if is_plaid_connection_due(c)]
            if not due:
                return
            transport = getattr(self.app.state, "plaid_transport", None) or DefaultPlaidTransport()
            broker = self.app.state.sse_broker
            for conn in due:
                ctx = ViewerContext(user_id=conn.owner_user_id, household_id=conn.household_id, session_id="scheduler")
                try:
                    res = sync_plaid_connection(
                        db=db,
                        ctx=ctx,
                        dek=bytes(runtime.dek),
                        transport=transport,
                        conn=conn,
                        is_batch_sync=True,
                    )
                    st = str(res.get("status") or "")
                    if st == "needs_reauth":
                        if self._loop is not None:
                            for u in users:
                                asyncio.run_coroutine_threadsafe(
                                    broker.publish_to_user(u.id, "reauth_needed", {"connection_id": conn.id}),
                                    self._loop,
                                )
                    elif st in ("success", "partial"):
                        self.last_plaid_sync_at = datetime.now(timezone.utc).isoformat()
                        if self._loop is not None:
                            for u in users:
                                asyncio.run_coroutine_threadsafe(
                                    broker.publish_to_user(u.id, "sync_completed", {"connection_id": conn.id}),
                                    self._loop,
                                )
                except PlaidItemLoginRequired:
                    if self._loop is not None:
                        for u in users:
                            asyncio.run_coroutine_threadsafe(
                                broker.publish_to_user(u.id, "reauth_needed", {"connection_id": conn.id}),
                                self._loop,
                            )
                except Exception as exc:
                    logger.warning("scheduler_plaid_sync_failed (%s): %s", conn.id, exc)

    async def handle_inbox_file_detected(self, file_path: str) -> None:
        runtime = getattr(self.app.state, "vault_runtime", None)
        if runtime is None or not runtime.is_unlocked or runtime.engine is None:
            return
        from app.services.inbox_service import scan_watch_folder

        def _scan() -> tuple[list[str], dict[str, Any]]:
            with Session(runtime.engine) as db:
                users = list(db.scalars(select(User)))
                if not users:
                    return [], {}
                res = scan_watch_folder(db, users[0].household_id)
                return [u.id for u in users], res

        user_ids, res = await asyncio.to_thread(_scan)
        self.last_inbox_event_at = datetime.now(timezone.utc).isoformat()
        broker = self.app.state.sse_broker
        for uid in user_ids:
            await broker.publish_to_user(
                uid,
                "inbox_file_detected",
                {"file": Path(file_path).name, "staged": res.get("staged_count", 0)},
            )
