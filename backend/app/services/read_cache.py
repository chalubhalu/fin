"""Thread-safe write-invalidated short-TTL read cache for Fin analytics & planning (v3.13.0)."""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable
from typing import Any

from app.db.repository import ViewerContext

DEFAULT_TTL_SECONDS = 30.0
_MAX_ENTRIES = 512

_LOCK = threading.Lock()
_GENERATION = 0
_CACHE: dict[tuple[Any, ...], tuple[float, Any]] = {}


def get_read_cache_generation() -> int:
    with _LOCK:
        return _GENERATION


def bump_read_cache_generation() -> int:
    """Increment cache generation and drop stale entries after any write."""
    global _GENERATION
    with _LOCK:
        _GENERATION += 1
        _CACHE.clear()
        return _GENERATION


def clear_read_cache() -> None:
    """Clear all cached entries."""
    with _LOCK:
        _CACHE.clear()


def get_cached(key: tuple[Any, ...]) -> Any | None:
    now = time.monotonic()
    with _LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at <= now:
            _CACHE.pop(key, None)
            return None
        return copy.deepcopy(value)


def set_cached(key: tuple[Any, ...], value: Any, ttl_seconds: float = DEFAULT_TTL_SECONDS) -> None:
    now = time.monotonic()
    expires_at = now + max(0.1, float(ttl_seconds))
    snapshot = copy.deepcopy(value)
    with _LOCK:
        if len(_CACHE) >= _MAX_ENTRIES:
            expired = [k for k, (exp, _v) in _CACHE.items() if exp <= now]
            for k in expired:
                _CACHE.pop(k, None)
            if len(_CACHE) >= _MAX_ENTRIES:
                oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
                _CACHE.pop(oldest_key, None)
        _CACHE[key] = (expires_at, snapshot)


def cached_call[T](
    namespace: str,
    ctx: ViewerContext,
    scope: str,
    extra_key: Any,
    fn: Callable[[], T],
    *,
    ttl_seconds: float = DEFAULT_TTL_SECONDS,
) -> T:
    """Execute fn() with short-TTL, write-invalidated caching keyed by (gen, hh, user, scope, ns, extra)."""
    with _LOCK:
        gen = _GENERATION
    key = (gen, ctx.household_id, ctx.user_id, scope, namespace, extra_key)
    hit = get_cached(key)
    if hit is not None:
        return hit  # type: ignore[return-value]
    result = fn()
    with _LOCK:
        post_gen = _GENERATION
    if post_gen == gen:
        set_cached(key, result, ttl_seconds=ttl_seconds)
    return result
