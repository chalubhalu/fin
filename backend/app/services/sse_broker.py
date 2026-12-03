"""Per-user ViewerContext-filtered Server-Sent Events (SSE) broker."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass
from collections.abc import AsyncIterator


@dataclass
class SseSubscriber:
    user_id: str
    queue: asyncio.Queue[str | None]


class SseBroker:
    """Manages active SSE subscribers per user_id; closes all streams on vault lock."""

    def __init__(self) -> None:
        self._subs: dict[str, list[SseSubscriber]] = defaultdict(list)

    def subscribe(self, user_id: str) -> SseSubscriber:
        sub = SseSubscriber(user_id=user_id, queue=asyncio.Queue(maxsize=100))
        self._subs[user_id].append(sub)
        return sub

    def unsubscribe(self, sub: SseSubscriber) -> None:
        lst = self._subs.get(sub.user_id)
        if lst and sub in lst:
            lst.remove(sub)

    async def publish_to_user(self, user_id: str, event_name: str, payload: dict) -> None:
        frame = f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"
        for sub in list(self._subs.get(user_id, [])):
            if not sub.queue.full():
                await sub.queue.put(frame)

    async def close_all(self) -> None:
        for subs in list(self._subs.values()):
            for sub in subs:
                await sub.queue.put(None)
        self._subs.clear()


async def stream_events(broker: SseBroker, sub: SseSubscriber) -> AsyncIterator[str]:
    """Yield SSE frames with periodic heartbeat until closed on disconnect or vault lock."""
    try:
        yield "event: heartbeat\ndata: {\"status\":\"connected\"}\n\n"
        while True:
            try:
                item = await asyncio.wait_for(sub.queue.get(), timeout=20.0)
                if item is None:
                    break
                yield item
            except TimeoutError:
                yield "event: heartbeat\ndata: {}\n\n"
    finally:
        broker.unsubscribe(sub)
