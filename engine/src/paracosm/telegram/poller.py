"""The long-poll loop and the inbox behind it.

An update is written to the inbox before its receipt is confirmed to Telegram. If the
process dies between "received" and "answered", the update is still in the inbox at the
next start and is handled then. If Telegram delivers an update twice, the inbox keeps one.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB
from paracosm.telegram.client import (
    DEFAULT_ALLOWED_UPDATES,
    Bot,
    TelegramError,
    TelegramTimeout,
    TelegramUnreachable,
)

PLATFORM = "telegram"
OFFSET_KEY = "telegram:offset"
HEARTBEAT_KEY = "telegram:last_poll"
INBOX_KEEP_SECONDS = 3 * 86_400.0


class Inbox:
    def __init__(self, db: MainDB, clock: Clock | None = None, platform: str = PLATFORM) -> None:
        self.db = db
        self.clock = clock or SystemClock()
        self.platform = platform

    def put(self, update_id: int | str, payload: dict[str, Any]) -> bool:
        """Store an update. Returns False if it was already here."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO inbox (platform, update_id, payload, received_at) "
                "VALUES (?, ?, ?, ?)",
                (self.platform, str(update_id), json.dumps(payload), self.clock.now()),
            )
            return cur.rowcount == 1

    def done(self, update_id: int | str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE inbox SET done_at = COALESCE(done_at, ?) "
                "WHERE platform = ? AND update_id = ?",
                (self.clock.now(), self.platform, str(update_id)),
            )

    def pending(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT payload FROM inbox WHERE platform = ? AND done_at IS NULL "
            "ORDER BY CAST(update_id AS INTEGER)",
            (self.platform,),
        )
        return [json.loads(r["payload"]) for r in rows]

    def prune(self) -> int:
        """Forget handled updates older than a few days."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "DELETE FROM inbox WHERE platform = ? AND done_at IS NOT NULL AND done_at < ?",
                (self.platform, self.clock.now() - INBOX_KEEP_SECONDS),
            )
            return cur.rowcount


class PollerConflict(RuntimeError):
    """Another process is polling this bot token. Only one may."""


class Poller:
    def __init__(
        self,
        bot: Bot,
        db: MainDB,
        on_update: Callable[[dict[str, Any]], None],
        *,
        clock: Clock | None = None,
        long_poll_seconds: int = 25,
        allowed_updates: Sequence[str] = DEFAULT_ALLOWED_UPDATES,
        on_beat: Callable[[], None] | None = None,
        wanted: Callable[[dict[str, Any]], bool] | None = None,
    ) -> None:
        self.bot = bot
        self.db = db
        self.on_update = on_update
        self.clock = clock or SystemClock()
        self.inbox = Inbox(db, self.clock)
        self.long_poll_seconds = long_poll_seconds
        self.allowed_updates = tuple(allowed_updates)
        self.on_beat = on_beat
        # Says whether an update is for the bot at all. One that is not (a group's own
        # talk, when Telegram sends it anyway) is never written anywhere, inbox included.
        self.wanted = wanted

    def offset(self) -> int:
        return int(self.db.kv_get(OFFSET_KEY, "0") or 0)

    def replay_pending(self) -> int:
        """Hand over updates that were received but not finished before a restart."""
        pending = self.inbox.pending()
        for update in pending:
            self.on_update(update)
        return len(pending)

    def poll_once(self, timeout: int | None = None) -> int:
        offset = self.offset()
        updates = self.bot.get_updates(
            offset=offset,
            timeout=self.long_poll_seconds if timeout is None else timeout,
            allowed_updates=self.allowed_updates,
        )
        fresh: list[dict[str, Any]] = []
        for update in updates:
            update_id = int(update["update_id"])
            offset = max(offset, update_id + 1)
            if self.wanted is not None and not self.wanted(update):
                continue
            if self.inbox.put(update_id, update):
                fresh.append(update)
        # Receipt is confirmed (the offset moves) only after every update is in the inbox.
        self.db.kv_set(OFFSET_KEY, str(offset))
        self.db.kv_set(HEARTBEAT_KEY, repr(self.clock.now()))
        if self.on_beat is not None:
            self.on_beat()
        for update in fresh:
            self.on_update(update)
        return len(fresh)

    def run(self, stop: threading.Event) -> None:
        """Poll until told to stop. Network trouble backs off; it never ends the loop."""
        backoff = 1.0
        self.replay_pending()
        while not stop.is_set():
            try:
                self.poll_once()
                backoff = 1.0
            except TelegramError as exc:
                if exc.code == 409:
                    raise PollerConflict(exc.description) from exc
                wait = exc.retry_after if exc.retry_after else backoff
                stop.wait(min(float(wait), 60.0))
                backoff = min(backoff * 2, 30.0)
            except (TelegramTimeout, TelegramUnreachable):
                stop.wait(backoff)
                backoff = min(backoff * 2, 30.0)
