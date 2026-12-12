"""In-process log fan-out for live SSE viewers."""

from __future__ import annotations

import asyncio
from collections import defaultdict


class LogHub:
    def __init__(self) -> None:
        self._subscribers: dict[int, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, task_id: int, maxsize: int = 1000) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._subscribers[task_id].add(queue)
        return queue

    def unsubscribe(self, task_id: int, queue: asyncio.Queue) -> None:
        subscribers = self._subscribers.get(task_id)
        if subscribers is not None:
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(task_id, None)

    def publish(self, task_id: int, payload: dict) -> None:
        for queue in list(self._subscribers.get(task_id, ())):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Slow viewer: drop oldest line instead of blocking the run.
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    queue.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

    def clear(self) -> None:
        self._subscribers.clear()


log_hub = LogHub()
