import asyncio
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable

Handler = Callable[[dict[str, Any]], Awaitable[None]]

log = logging.getLogger("maid.bus")


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def on(self, topic: str, handler: Handler) -> None:
        self._subs[topic].append(handler)

    async def emit(self, topic: str, payload: dict[str, Any]) -> None:
        for h in list(self._subs.get(topic, [])):
            asyncio.create_task(self._safe_run(topic, h, payload))

    @staticmethod
    async def _safe_run(topic: str, handler: Handler, payload: dict[str, Any]) -> None:
        try:
            await handler(payload)
        except Exception:
            log.exception("handler crashed for topic=%s", topic)


bus = EventBus()
