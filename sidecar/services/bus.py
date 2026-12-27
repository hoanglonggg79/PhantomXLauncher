from __future__ import annotations

import asyncio
import uuid
from typing import Dict, List, Optional
from dataclasses import dataclass, field
from datetime import datetime, timezone

from loguru import logger

from sidecar.logging_config import plain_log

MAX_QUEUED_EVENTS = 2000
RESULT_TTL_SECONDS = 120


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


@dataclass
class TaskStream:
    backlog: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(MAX_QUEUED_EVENTS))
    listeners: set[asyncio.Queue] = field(default_factory=set)
    result: Optional[CompleteEvent] = None


class EventBus:

    def __init__(self):
        self._streams: Dict[str, TaskStream] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def create_task(self) -> str:
        task_id = str(uuid.uuid4())
        self._streams[task_id] = TaskStream()
        logger.debug(f"EventBus: {task_id} created")
        return task_id

    def subscribe(self, task_id: str) -> Optional[asyncio.Queue]:
        stream = self._streams.get(task_id)
        if stream is None:
            return None
        queue = asyncio.Queue(MAX_QUEUED_EVENTS)
        if not stream.backlog.empty():
            queue, stream.backlog = stream.backlog, queue
        elif stream.result is not None:
            queue.put_nowait(stream.result)
        stream.listeners.add(queue)
        return queue

    def unsubscribe(self, task_id: str, queue: asyncio.Queue):
        stream = self._streams.get(task_id)
        if stream is not None:
            stream.listeners.discard(queue)

    def active_tasks(self) -> List[str]:
        return [key for key, stream in self._streams.copy().items() if stream.result is None]

    @staticmethod
    def _deliver(queue: asyncio.Queue, event) -> None:
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(event)

    def _publish(self, task_id: str, event: ProgressEvent | LogEvent | CompleteEvent):
        # Queue ownership and terminal replay are serialized on the SSE event loop.
        stream = self._streams.get(task_id)
        if stream is None or stream.result is not None:
            return
        for queue in stream.listeners or (stream.backlog,):
            self._deliver(queue, event)
        if isinstance(event, CompleteEvent):
            stream.result = event
            asyncio.get_running_loop().call_later(RESULT_TTL_SECONDS, self._streams.pop, task_id, None)

    def _emit(self, task_id: str, event: ProgressEvent | LogEvent | CompleteEvent):
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._publish, task_id, event)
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
