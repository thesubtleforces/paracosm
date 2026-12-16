"""Background jobs: slow work that must not hold up a turn.

Planning the rest of a story, making a picture, ticking a living world: each is a row in
the jobs table, so it survives a restart and is retried if it fails. A job does its slow
part (a model or media call) off the table's queue, then writes its result through the
table's queue like any turn, so two writers never touch one table at once.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.ids import JOB, new_id
from paracosm.store.db import MainDB

MAX_ATTEMPTS = 3
STUCK_AFTER_SECONDS = 300.0
PICTURE = "picture"  # the job that makes a scene's own picture (media/studio.py)


def owed_a_picture(items: Iterable[Mapping[str, Any]]) -> bool:
    """Whether what a scene leaves behind it includes a picture of that scene. The scene
    then says so, and a screen that sets a picture over its scene keeps the place for it
    from the start: nothing moves when the picture comes."""
    return any(item.get("kind") == "job" and item.get("job") == PICTURE for item in items)


@dataclass(frozen=True)
class Job:
    id: str
    kind: str
    table_id: str | None
    payload: dict[str, Any]
    priority: int
    attempts: int


class RetryLater(Exception):
    """Raise from a handler to run the job again after a delay."""

    def __init__(self, seconds: float = 5.0, why: str = "") -> None:
        super().__init__(why or f"retry in {seconds:g}s")
        self.seconds = seconds


class Jobs:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def add(
        self,
        kind: str,
        *,
        table_id: str | None = None,
        payload: Mapping[str, Any] | None = None,
        job_id: str | None = None,
        priority: int = 5,
        delay: float = 0.0,
    ) -> str:
        """Queue a job. Adding the same ``job_id`` twice queues it once."""
        jid = job_id or new_id(JOB)
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO jobs (id, kind, table_id, payload, priority, run_at, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    jid,
                    kind,
                    table_id,
                    json.dumps(dict(payload or {})),
                    priority,
                    now + delay,
                    now,
                    now,
                ),
            )
        return jid

    def claim(self, kinds: Collection[str] | None = None) -> Job | None:
        """Take the most urgent job that is due, or None.

        ``kinds`` names the kinds of job the caller can do. Anything else is left where it
        is, for a process that can: a command run from the terminal must never swallow a
        refund or a message that only the running bot knows how to send.
        """
        now = self.clock.now()
        if kinds is not None and not kinds:
            return None
        only = ""
        params: list[object] = [now]
        if kinds is not None:
            only = f" AND kind IN ({', '.join('?' for _ in kinds)})"
            params.extend(sorted(kinds))
        with self.db.tx() as conn:
            # A job left "running" by a process that died is put back in line.
            conn.execute(
                "UPDATE jobs SET status = 'pending' WHERE status = 'running' AND updated_at < ?",
                (now - STUCK_AFTER_SECONDS,),
            )
            row = conn.execute(
                f"SELECT * FROM jobs WHERE status = 'pending' AND run_at <= ?{only} "
                "ORDER BY priority, run_at, created_at LIMIT 1",
                params,
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = ? "
                "WHERE id = ?",
                (now, row["id"]),
            )
        return Job(
            id=row["id"],
            kind=row["kind"],
            table_id=row["table_id"],
            payload=json.loads(row["payload"] or "{}"),
            priority=int(row["priority"]),
            attempts=int(row["attempts"]) + 1,
        )

    def touch(self, job_id: str) -> None:
        """Say that a running job is still being worked on. One that says nothing for
        ``STUCK_AFTER_SECONDS`` is taken for a job whose process died and is put back in
        line. So a job that can take longer than that says so as it goes, and is not
        started a second time beside itself."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE jobs SET updated_at = ? WHERE id = ? AND status = 'running'",
                (self.clock.now(), job_id),
            )

    def finish(self, job_id: str, status: str = "done") -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, updated_at = ? WHERE id = ?",
                (status, self.clock.now(), job_id),
            )

    def retry(self, job_id: str, delay: float) -> None:
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'pending', run_at = ?, updated_at = ? WHERE id = ?",
                (now + delay, now, job_id),
            )

    def status(self, job_id: str) -> str | None:
        value = self.db.scalar("SELECT status FROM jobs WHERE id = ?", (job_id,))
        return None if value is None else str(value)

    def pending(self, kind: str | None = None) -> int:
        sql = "SELECT COUNT(*) FROM jobs WHERE status IN ('pending', 'running')"
        params: tuple[Any, ...] = ()
        if kind is not None:
            sql += " AND kind = ?"
            params = (kind,)
        return int(self.db.scalar(sql, params) or 0)


Handler = Callable[[Job], None]


class JobRunner:
    def __init__(
        self,
        jobs: Jobs,
        handlers: Mapping[str, Handler] | None = None,
        *,
        on_failure: Callable[[Job, Exception], None] | None = None,
    ) -> None:
        self.jobs = jobs
        self.handlers: dict[str, Handler] = dict(handlers or {})
        self.on_failure = on_failure
        self._threads: list[threading.Thread] = []
        self._stop = threading.Event()

    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    def run_one(self) -> bool:
        """Run the next due job, if any. Returns whether one ran."""
        job = self.jobs.claim(tuple(self.handlers))
        if job is None:
            return False
        handler = self.handlers[job.kind]
        try:
            handler(job)
        except RetryLater as later:
            if job.attempts >= MAX_ATTEMPTS:
                self._failed(job, later)
            else:
                self.jobs.retry(job.id, later.seconds)
        except Exception as exc:  # a job must never take the runner down with it
            if job.attempts >= MAX_ATTEMPTS:
                self._failed(job, exc)
            else:
                self.jobs.retry(job.id, 5.0 * job.attempts)
        else:
            self.jobs.finish(job.id)
        return True

    def run_due(self, limit: int = 100) -> int:
        """Run every job that is due right now. Used by tests and at shutdown."""
        ran = 0
        while ran < limit and self.run_one():
            ran += 1
        return ran

    def _failed(self, job: Job, exc: Exception) -> None:
        self.jobs.finish(job.id, "failed")
        if self.on_failure is not None:
            self.on_failure(job, exc)

    def start(self, workers: int = 2, idle_seconds: float = 0.5) -> None:
        def loop() -> None:
            while not self._stop.is_set():
                if not self.run_one():
                    self._stop.wait(idle_seconds)

        for index in range(workers):
            thread = threading.Thread(target=loop, name=f"jobs-{index}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=10)
        self._threads.clear()
