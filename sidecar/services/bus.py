from __future__ import annotations

import asyncio
import uuid
from typing import Dict, List, Optional
from dataclasses import dataclass
from datetime import datetime, timezone

from loguru import logger

from sidecar.logging_config import plain_log

MAX_QUEUED_EVENTS = 2000


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class ProgressEvent:
    task_id: str
    current: int
    total: int
    label: str
    timestamp: str


@dataclass
class LogEvent:
    task_id: str
    level: str
    message: str
    timestamp: str


@dataclass
class CompleteEvent:
    task_id: str
    success: bool
    result: Optional[dict]
    timestamp: str


class EventBus:

    def __init__(self):
        self._subscribers: Dict[str, asyncio.Queue] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def create_task(self) -> str:
        task_id = str(uuid.uuid4())
        self._subscribers[task_id] = asyncio.Queue(maxsize=MAX_QUEUED_EVENTS)
        logger.debug(f"EventBus: {task_id} created")
        return task_id

    def subscribe(self, task_id: str) -> asyncio.Queue:
        if self._loop is None:
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                pass

        if task_id not in self._subscribers:
            self._subscribers[task_id] = asyncio.Queue(maxsize=MAX_QUEUED_EVENTS)
            logger.debug(f"EventBus: {task_id} subscribed (queue created on demand)")

        return self._subscribers[task_id]

    def unsubscribe(self, task_id: str):
        if self._subscribers.pop(task_id, None) is not None:
            logger.debug(f"EventBus: {task_id} unsubscribed")

    def active_tasks(self) -> List[str]:
        return list(self._subscribers.keys())

    @staticmethod
    def _deliver(queue: asyncio.Queue, event) -> None:
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(event)

    def _emit(self, task_id: str, event: ProgressEvent | LogEvent | CompleteEvent):
        queue = self._subscribers.get(task_id)
        if queue is None:
            logger.debug(f"EventBus: {task_id} has no queue, dropping event")
            return

        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._deliver, queue, event)
        else:
            logger.warning(f"EventBus: loop not running, cannot emit to {task_id}")

    def emit_progress(self, task_id: str, current: int, total: int, label: str):
        self._emit(
            task_id,
            ProgressEvent(
                task_id=task_id,
                current=int(current or 0),
                total=int(total or 0),
                label=plain_log(str(label or "")),
                timestamp=now_iso(),
            ),
        )

    def emit_log(self, task_id: str, message: str, level: str = "info"):
        self._emit(
            task_id,
            LogEvent(task_id=task_id, level=level, message=plain_log(str(message)), timestamp=now_iso()),
        )

    def emit_complete(self, task_id: str, success: bool, result: Optional[dict] = None):
        self._emit(
            task_id,
            CompleteEvent(task_id=task_id, success=success, result=result, timestamp=now_iso()),
        )
        logger.info(f"EventBus: {task_id} completed (success={success})")


_bus_instance: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    global _bus_instance
    if _bus_instance is None:
        _bus_instance = EventBus()
    return _bus_instance
