"""Thread-safe Privacy Egress Monitor & Strict Offline Mode gate (v2.29.0)."""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import datetime, UTC
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ALLOWLIST_PATTERNS: tuple[str, ...] = (
    "*.plaid.com",
    "*.cloudflareaccess.com",
    "query1.finance.yahoo.com",
    "query2.finance.yahoo.com",
    "fc.yahoo.com",
    "finnhub.io",
    "api.tiingo.com",
    "stooq.com",
    "api.coingecko.com",
    "127.0.0.1",
    "localhost",
)

_EXACT_ALLOWED_HOSTS: frozenset[str] = frozenset(
    {
        "query1.finance.yahoo.com",
        "query2.finance.yahoo.com",
        "fc.yahoo.com",
        "finnhub.io",
        "api.tiingo.com",
        "stooq.com",
        "api.coingecko.com",
        "127.0.0.1",
        "localhost",
    }
)


def _extract_host(url_or_host: str) -> str:
    raw = (url_or_host or "").strip()
    if "://" in raw:
        parsed = urlparse(raw)
        return (parsed.hostname or "").strip().lower()
    return raw.lower().split("/")[0].split(":")[0]


def is_host_allowlisted(host: str) -> bool:
    h = (host or "").strip().lower()
    if not h:
        return False
    if h in _EXACT_ALLOWED_HOSTS:
        return True
    if h == "plaid.com" or h.endswith(".plaid.com") or h.endswith(".cloudflareaccess.com"):
        return True
    return False


class EgressMonitor:
    """In-memory ring buffer + strict offline mode enforcement for all outbound HTTP calls."""

    def __init__(self, maxlen: int = 200) -> None:
        self._lock = threading.Lock()
        self._events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._strict_offline_mode: bool = False
        self._state_file: Path | None = None

    def configure_storage(self, data_dir: Path) -> None:
        with self._lock:
            self._state_file = data_dir / "privacy_egress.json"
            if self._state_file.is_file():
                try:
                    data = json.loads(self._state_file.read_text(encoding="utf-8"))
                    self._strict_offline_mode = bool(data.get("strict_offline_mode", False))
                except Exception:
                    pass

    def is_strict_offline(self) -> bool:
        with self._lock:
            return self._strict_offline_mode

    def set_strict_offline_mode(self, enabled: bool) -> bool:
        with self._lock:
            self._strict_offline_mode = bool(enabled)
            if self._state_file is not None:
                try:
                    self._state_file.parent.mkdir(parents=True, exist_ok=True)
                    self._state_file.write_text(
                        json.dumps({"strict_offline_mode": self._strict_offline_mode}),
                        encoding="utf-8",
                    )
                except Exception:
                    pass
            return self._strict_offline_mode

    def check_outbound(
        self,
        url_or_host: str,
        *,
        provider: str,
        method: str = "GET",
    ) -> tuple[bool, str | None]:
        """Check allowlist & strict_offline_mode; immediately records blocked attempts."""
        host = _extract_host(url_or_host)
        with self._lock:
            if self._strict_offline_mode:
                self._append_locked(
                    host=host,
                    provider=provider,
                    method=method,
                    status_code=None,
                    allowed=False,
                    blocked_reason="strict_offline_mode",
                    bytes_received=0,
                )
                return False, "strict_offline_mode"
            if not is_host_allowlisted(host):
                self._append_locked(
                    host=host,
                    provider=provider,
                    method=method,
                    status_code=None,
                    allowed=False,
                    blocked_reason="host_not_in_allowlist",
                    bytes_received=0,
                )
                return False, "host_not_in_allowlist"
            return True, None

    def record_allowed(
        self,
        url_or_host: str,
        *,
        provider: str,
        method: str = "GET",
        status_code: int | None = 200,
        bytes_received: int = 0,
    ) -> None:
        host = _extract_host(url_or_host)
        with self._lock:
            self._append_locked(
                host=host,
                provider=provider,
                method=method,
                status_code=status_code,
                allowed=True,
                blocked_reason=None,
                bytes_received=max(0, int(bytes_received)),
            )

    def _append_locked(
        self,
        *,
        host: str,
        provider: str,
        method: str,
        status_code: int | None,
        allowed: bool,
        blocked_reason: str | None,
        bytes_received: int,
    ) -> None:
        self._events.append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "host": host,
                "provider": provider,
                "method": method.upper(),
                "status_code": status_code,
                "allowed": allowed,
                "blocked_reason": blocked_reason,
                "bytes_received": bytes_received,
            }
        )

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            events = list(reversed(self._events))
            allowed_count = sum(1 for e in events if e["allowed"])
            blocked_count = sum(1 for e in events if not e["allowed"])
            return {
                "strict_offline_mode": self._strict_offline_mode,
                "allowlist": list(ALLOWLIST_PATTERNS),
                "allowed_count": allowed_count,
                "blocked_count": blocked_count,
                "recent_requests": events,
            }


egress_monitor = EgressMonitor()
