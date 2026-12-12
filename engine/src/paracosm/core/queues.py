"""One queue per table: one turn at a time, in the order the actions arrived.

Turns, world ticks, the background planner and media jobs all write through the same
queue for their table, so two writers never touch one table's state at once. Different
tables run in parallel.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, TypeVar

T = TypeVar("T")


class TableQueues:
    def __init__(self, workers: int = 8, name: str = "table") -> None:
        self._pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix=name)
        self._lock = threading.Lock()
        self._queues: dict[str, deque[tuple[Callable[[], Any], Future[Any]]]] = {}
        self._active: set[str] = set()
        self._idle = threading.Condition(self._lock)
        self._closed = False

    def submit(self, key: str, fn: Callable[[], T]) -> Future[T]:
        """Queue ``fn`` behind everything already queued for ``key``."""
        future: Future[T] = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("queues are shut down")
            self._queues.setdefault(key, deque()).append((fn, future))
            if key not in self._active:
                self._active.add(key)
                self._pool.submit(self._run_one, key)
        return future

    def _run_one(self, key: str) -> None:
        # One item per pool task: after each item the table goes to the back of the
        # pool's line, so a busy table cannot starve the others.
        with self._lock:
            queue = self._queues.get(key)
            if not queue:
                self._finish_key(key)
                return
            fn, future = queue.popleft()
        if future.set_running_or_notify_cancel():
            try:
                result = fn()
            except BaseException as exc:  # the queue must outlive any one failure
                future.set_exception(exc)
            else:
                future.set_result(result)
        with self._lock:
            if self._queues.get(key) and not self._closed:
                self._pool.submit(self._run_one, key)
            else:
                self._finish_key(key)

    def _finish_key(self, key: str) -> None:
        # Caller holds the lock.
        if not self._queues.get(key):
            self._queues.pop(key, None)
        self._active.discard(key)
        if not self._active:
            self._idle.notify_all()

    def pending(self, key: str | None = None) -> int:
        with self._lock:
            if key is not None:
                return len(self._queues.get(key, ()))
            return sum(len(q) for q in self._queues.values())

    def busy(self) -> bool:
        with self._lock:
            return bool(self._active)

    def join(self, timeout: float | None = None) -> bool:
        """Wait until every queue is empty. Returns False on timeout."""
        with self._idle:
            return self._idle.wait_for(lambda: not self._active, timeout=timeout)

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            self._closed = True
        self._pool.shutdown(wait=wait)
