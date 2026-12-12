"""How fast one player may act, and how many newcomers the game takes in a day.

Both limits fail safe. Too many taps in a minute are dropped, not queued, so a flood never
builds a backlog. When the day's places for new players are taken, a newcomer gets a place
in line and a message when their seat is ready; nobody already playing is turned away.
"""

from __future__ import annotations

import threading
from collections import deque

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

WINDOW_SECONDS = 60.0
DAY_SECONDS = 86_400.0


class RateLimiter:
    """At most ``per_minute`` actions from one key in any minute. Kept in memory: a restart
    forgets it, which errs toward letting people play."""

    def __init__(self, clock: Clock | None = None, per_minute: int = 20) -> None:
        self.clock = clock or SystemClock()
        self.per_minute = max(1, per_minute)
        self._seen: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock.now()
        with self._lock:
            window = self._seen.setdefault(key, deque())
            while window and now - window[0] >= WINDOW_SECONDS:
                window.popleft()
            if len(window) >= self.per_minute:
                return False
            window.append(now)
            if len(self._seen) > 10_000:  # forget keys that have gone quiet
                for stale in [k for k, w in self._seen.items() if not w or now - w[-1] > 3600]:
                    del self._seen[stale]
            return True


class Admissions:
    """Who has a seat, who is waiting, and how many new seats are left today."""

    def __init__(self, db: MainDB, clock: Clock | None = None, per_day: int = 50) -> None:
        self.db = db
        self.clock = clock or SystemClock()
        self.per_day = max(0, per_day)

    def admitted(self, player_id: str) -> bool:
        row = self.db.query_one(
            "SELECT admitted_at FROM waitlist WHERE player_id = ?", (player_id,)
        )
        return row is not None and row["admitted_at"] is not None

    def places_left(self) -> int:
        taken = self.db.scalar(
            "SELECT COUNT(*) FROM waitlist WHERE admitted_at >= ?",
            (self.clock.now() - DAY_SECONDS,),
        )
        return max(0, self.per_day - int(taken or 0))

    def position(self, player_id: str) -> int:
        """A waiting player's place in line, from 1. 0 if they are not waiting."""
        row = self.db.query_one(
            "SELECT rowid AS seq, admitted_at FROM waitlist WHERE player_id = ?", (player_id,)
        )
        if row is None or row["admitted_at"] is not None:
            return 0
        # The order is the order of asking (the row's insertion number), never the clock:
        # two people who ask in the same instant still have a first and a second.
        ahead = self.db.scalar(
            "SELECT COUNT(*) FROM waitlist WHERE admitted_at IS NULL AND rowid < ?",
            (row["seq"],),
        )
        return int(ahead or 0) + 1

    def admit(self, player_id: str, *, counts: bool = True) -> None:
        """Give a player their seat. ``counts=False`` is for people who were playing before
        the doors opened: they take no one's place."""
        now = self.clock.now()
        stamp = now if counts else 0.0
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO waitlist (player_id, joined_at, admitted_at) VALUES (?, ?, ?) "
                "ON CONFLICT(player_id) DO UPDATE SET admitted_at = "
                "COALESCE(waitlist.admitted_at, excluded.admitted_at)",
                (player_id, now, stamp),
            )

    def request(self, player_id: str, *, room: bool = True) -> int:
        """Ask for a seat. Returns 0 if the player has one now, else their place in line.

        ``room`` is False when the game is not taking newcomers at all just now (free play
        is paused); everyone new then waits.
        """
        if self.admitted(player_id):
            return 0
        # One transaction, so that people who ask in the same instant are counted one after
        # another: each sees the ones before them, and nobody waits while there is room.
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO waitlist (player_id, joined_at) VALUES (?, ?)",
                (player_id, self.clock.now()),
            )
            place = self.position(player_id)
            if room and 1 <= place <= self.places_left():
                # There is room for everyone ahead of them as well, so no one is passed.
                self.admit(player_id)
                return 0
            return place

    def admit_waiting(self, *, room: bool = True) -> list[str]:
        """Seat as many waiting players as there are places for, first come first."""
        if not room:
            return []
        rows = self.db.query(
            "SELECT player_id FROM waitlist WHERE admitted_at IS NULL ORDER BY rowid LIMIT ?",
            (self.places_left(),),
        )
        seated = [str(row["player_id"]) for row in rows]
        for player_id in seated:
            self.admit(player_id)
        return seated

    def to_notify(self) -> list[str]:
        """Players who were seated from the line and have not been told yet."""
        rows = self.db.query(
            "SELECT player_id FROM waitlist WHERE admitted_at > joined_at "
            "AND notified_at IS NULL ORDER BY rowid"
        )
        return [str(row["player_id"]) for row in rows]

    def mark_notified(self, player_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE waitlist SET notified_at = ? WHERE player_id = ?",
                (self.clock.now(), player_id),
            )

    def waiting(self) -> int:
        return int(self.db.scalar("SELECT COUNT(*) FROM waitlist WHERE admitted_at IS NULL") or 0)

    def forget(self, player_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM waitlist WHERE player_id = ?", (player_id,))
