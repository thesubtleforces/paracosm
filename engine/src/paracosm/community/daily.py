"""The Daily: one chapter a day, played alone by everyone, and compared.

Chapters are written and approved ahead of time. Each day one of them takes its turn: the
next new chapter if there is one, and otherwise an earlier one again, so that a week in
which the maker writes nothing still has a chapter every day. When a day is over, the
ending most players reached is written down as what happened, and the next chapter of the
same serial opens from there.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from paracosm.clock import Clock, SystemClock
from paracosm.game.models import from_json, to_json
from paracosm.game.spine import Spine
from paracosm.game.worlds import World
from paracosm.store.db import MainDB

STATUSES = ("draft", "approved", "retired")


@dataclass(frozen=True)
class Entry:
    """One chapter of a serial."""

    id: int
    serial: str
    chapter: int
    world: World
    spine: Spine
    previously: dict[str, str]
    status: str

    def ending_title(self, ending_id: str | None) -> str:
        return next((e.title for e in self.spine.endings if e.id == ending_id), "")


@dataclass(frozen=True)
class Day:
    """A chapter's turn on the calendar."""

    day: str
    entry: Entry
    rerun: bool
    before: Entry | None  # the chapter this one follows, if it has run
    canon: str  # how that one ended for most players ("" if it has not run or nobody played)


@dataclass(frozen=True)
class Play:
    day: str
    player_id: str
    ending_id: str | None
    finished: bool


class Daily:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    # -- chapters ------------------------------------------------------------------------------

    def add(
        self, serial: str, world: World, spine: Spine, previously: dict[str, str] | None = None
    ) -> int:
        """Keep a new chapter as a draft, as the next one of its serial."""
        serial = " ".join(serial.split())[:60] or "The Daily"
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(chapter), 0) AS n FROM dailies WHERE serial = ?", (serial,)
            ).fetchone()
            cur = conn.execute(
                "INSERT INTO dailies (serial, chapter, world, spine, previously, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    serial,
                    int(row["n"]) + 1,
                    json.dumps(to_json(world), ensure_ascii=False),
                    json.dumps(spine.to_json(), ensure_ascii=False),
                    json.dumps(previously or {}, ensure_ascii=False),
                    self.clock.now(),
                ),
            )
            return int(cur.lastrowid or 0)

    def _entry(self, row: sqlite3.Row) -> Entry:
        return Entry(
            id=int(row["id"]),
            serial=str(row["serial"]),
            chapter=int(row["chapter"]),
            world=from_json(World, json.loads(row["world"])),
            spine=Spine.from_json(json.loads(row["spine"])),
            previously=dict(json.loads(row["previously"] or "{}")),
            status=str(row["status"]),
        )

    def get(self, daily_id: int) -> Entry | None:
        row = self.db.query_one("SELECT * FROM dailies WHERE id = ?", (daily_id,))
        return self._entry(row) if row else None

    def entries(self, status: str | None = None) -> list[Entry]:
        sql, params = "SELECT * FROM dailies", []
        if status is not None:
            sql, params = sql + " WHERE status = ?", [status]
        return [self._entry(r) for r in self.db.query(sql + " ORDER BY id", params)]

    def set_status(self, daily_id: int, status: str) -> bool:
        if status not in STATUSES:
            raise ValueError(status)
        with self.db.tx() as conn:
            cur = conn.execute("UPDATE dailies SET status = ? WHERE id = ?", (status, daily_id))
            return cur.rowcount == 1

    def set_previously(self, daily_id: int, ending_id: str, line: str) -> bool:
        entry = self.get(daily_id)
        if entry is None:
            return False
        lines = {**entry.previously, ending_id: " ".join(line.split())[:300]}
        with self.db.tx() as conn:
            conn.execute("UPDATE dailies SET previously = ? WHERE id = ?",
                         (json.dumps(lines, ensure_ascii=False), daily_id))  # fmt: skip
        return True

    # -- the calendar --------------------------------------------------------------------------

    def date(self, moment: float | None = None) -> str:
        at = self.clock.now() if moment is None else moment
        return datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%d")

    def today(self) -> Day | None:
        """Today's chapter, choosing it if today has none yet. None when nothing is
        approved. Days that are over are closed first, so that what most players did
        yesterday is known before today's chapter opens."""
        day = self.date()
        self.close_before(day)
        row = self.db.query_one("SELECT * FROM daily_days WHERE day = ?", (day,))
        if row is None:
            chosen = self._next()
            if chosen is None:
                return None
            entry, rerun = chosen
            with self.db.tx() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO daily_days (day, daily_id, rerun) VALUES (?, ?, ?)",
                    (day, entry.id, int(rerun)),
                )
            row = self.db.query_one("SELECT * FROM daily_days WHERE day = ?", (day,))
            assert row is not None
        entry_now = self.get(int(row["daily_id"]))
        if entry_now is None:
            return None
        before, canon = self._before(entry_now, day)
        return Day(day, entry_now, bool(row["rerun"]), before, canon)

    def _next(self) -> tuple[Entry, bool] | None:
        approved = self.entries("approved")
        if not approved:
            return None
        ran = {
            int(r["daily_id"]): str(r["last"])
            for r in self.db.query(
                "SELECT daily_id, MAX(day) AS last FROM daily_days GROUP BY daily_id"
            )
        }
        by_place = {(e.serial, e.chapter): e for e in approved}
        for entry in approved:
            if entry.id in ran:
                continue
            follows = by_place.get((entry.serial, entry.chapter - 1))
            if entry.chapter == 1 or (follows is not None and follows.id in ran):
                return entry, False
        # Nothing new: the chapter that has waited longest runs again.
        again = [e for e in approved if e.id in ran]
        if not again:
            return None
        return min(again, key=lambda e: (ran[e.id], e.id)), True

    def _before(self, entry: Entry, day: str) -> tuple[Entry | None, str]:
        """The chapter this one follows, and how it ended for most players the last time
        it ran before ``day``."""
        if entry.chapter <= 1:
            return None, ""
        row = self.db.query_one(
            "SELECT d.id AS id, y.canon AS canon FROM dailies d JOIN daily_days y "
            "ON y.daily_id = d.id WHERE d.serial = ? AND d.chapter = ? AND y.day < ? "
            "ORDER BY y.day DESC LIMIT 1",
            (entry.serial, entry.chapter - 1, day),
        )
        if row is None:
            return None, ""
        return self.get(int(row["id"])), str(row["canon"] or "")

    def close_before(self, day: str) -> None:
        """Write down, for every day that is over, the ending most players reached."""
        for row in self.db.query(
            "SELECT day FROM daily_days WHERE day < ? AND closed_at IS NULL ORDER BY day", (day,)
        ):
            counts = self.tally(str(row["day"]))
            canon = counts[0][0] if counts else None
            with self.db.tx() as conn:
                conn.execute(
                    "UPDATE daily_days SET canon = ?, closed_at = ? WHERE day = ? "
                    "AND closed_at IS NULL",
                    (canon, self.clock.now(), row["day"]),
                )

    def tally(self, day: str) -> list[tuple[str, int]]:
        """How many finished with each ending, the most common first. A tie goes to the
        ending the chapter lists first."""
        rows = self.db.query(
            "SELECT ending_id, COUNT(*) AS n FROM daily_plays WHERE day = ? "
            "AND ending_id IS NOT NULL GROUP BY ending_id",
            (day,),
        )
        counts = {str(r["ending_id"]): int(r["n"]) for r in rows}
        entry = self.entry_of(day)
        order = [e.id for e in entry.spine.endings] if entry else []
        place = {ending: index for index, ending in enumerate(order)}
        return sorted(counts.items(), key=lambda kv: (-kv[1], place.get(kv[0], 99), kv[0]))

    def entry_of(self, day: str) -> Entry | None:
        row = self.db.query_one("SELECT daily_id FROM daily_days WHERE day = ?", (day,))
        return self.get(int(row["daily_id"])) if row else None

    # -- plays ---------------------------------------------------------------------------------

    def begin(self, day: str, player_id: str) -> bool:
        """Note that a player has begun a day's chapter. False if they already had."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO daily_plays (day, player_id, started_at) VALUES (?, ?, ?)",
                (day, player_id, self.clock.now()),
            )
            return cur.rowcount == 1

    def play(self, day: str, player_id: str) -> Play | None:
        row = self.db.query_one(
            "SELECT * FROM daily_plays WHERE day = ? AND player_id = ?", (day, player_id)
        )
        if row is None:
            return None
        return Play(day, player_id, row["ending_id"], row["finished_at"] is not None)

    def finish(self, day: str, player_id: str, ending_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO daily_plays (day, player_id, started_at) VALUES (?, ?, ?)",
                (day, player_id, self.clock.now()),
            )
            conn.execute(
                "UPDATE daily_plays SET ending_id = ?, finished_at = ? WHERE day = ? "
                "AND player_id = ? AND finished_at IS NULL",
                (ending_id, self.clock.now(), day, player_id),
            )

    def forget_player(self, player_id: str) -> None:
        """A deleted account's goes are removed. What was written down as having happened
        on a day that is over stays as it was."""
        with self.db.tx() as conn:
            conn.execute("DELETE FROM daily_plays WHERE player_id = ?", (player_id,))
