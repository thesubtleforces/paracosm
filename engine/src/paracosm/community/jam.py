"""The world jam: once a month, players put forward a world of their own, and vote.

One entry each a month, a title and a sentence or two. Anyone who has finished a story may
vote, once for each entry and never for their own. The maker closes the month and the news
names the winner; making the winner into a starter world is the maker's own work, done by
hand, with the entrant's name on it.

Built, and switched off (``world_jam``) until there are enough players for an entry to
find voters.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from paracosm.clock import Clock, SystemClock
from paracosm.ids import new_id
from paracosm.store.db import MainDB

JAM = "jm"
MAX_TITLE, MAX_PITCH = 60, 280


class JamError(ValueError):
    """Why an entry or a vote was not taken: the word names the line to say."""


@dataclass(frozen=True)
class Entry:
    id: str
    month: str
    player_id: str
    title: str
    pitch: str
    votes: int


class Jam:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def month(self) -> str:
        return datetime.fromtimestamp(self.clock.now(), tz=UTC).strftime("%Y-%m")

    def entries(self, month: str | None = None) -> list[Entry]:
        rows = self.db.query(
            "SELECT e.*, (SELECT COUNT(*) FROM jam_votes v WHERE v.entry_id = e.id) AS votes "
            "FROM jam_entries e WHERE e.month = ? ORDER BY votes DESC, e.created_at",
            (month or self.month(),),
        )
        return [
            Entry(r["id"], r["month"], r["player_id"], r["title"], r["pitch"], int(r["votes"]))
            for r in rows
        ]

    def enter(self, player_id: str, title: str, pitch: str) -> Entry:
        title, pitch = " ".join(title.split())[:MAX_TITLE], " ".join(pitch.split())[:MAX_PITCH]
        if not title or not pitch:
            raise JamError("how")
        month = self.month()
        if self.db.query_one(
            "SELECT 1 FROM jam_entries WHERE month = ? AND player_id = ?", (month, player_id)
        ):
            raise JamError("one_each")
        entry_id = new_id(JAM)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO jam_entries (id, month, player_id, title, pitch, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (entry_id, month, player_id, title, pitch, self.clock.now()),
            )
        return Entry(entry_id, month, player_id, title, pitch, 0)

    def voted(self, player_id: str) -> set[str]:
        rows = self.db.query("SELECT entry_id FROM jam_votes WHERE player_id = ?", (player_id,))
        return {str(r["entry_id"]) for r in rows}

    def vote(self, entry_id: str, player_id: str) -> None:
        row = self.db.query_one("SELECT * FROM jam_entries WHERE id = ?", (entry_id,))
        if row is None or row["month"] != self.month():
            raise JamError("over")
        if row["player_id"] == player_id:
            raise JamError("own")
        with self.db.tx() as conn:
            taken = conn.execute(
                "INSERT OR IGNORE INTO jam_votes (entry_id, player_id, created_at) "
                "VALUES (?, ?, ?)",
                (entry_id, player_id, self.clock.now()),
            ).rowcount
        if not taken:
            raise JamError("already")

    def winner(self, month: str | None = None) -> Entry | None:
        found = self.entries(month)
        return found[0] if found and found[0].votes else None

    def forget_player(self, player_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM jam_votes WHERE player_id = ?", (player_id,))
            conn.execute("DELETE FROM jam_entries WHERE player_id = ?", (player_id,))
