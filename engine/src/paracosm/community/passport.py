"""The passport: what a finished story leaves with its player.

Every ending adds a stamp (which story, which of its endings), a keepsake that the next
story's hero carries, and a card with a start code that opens the same story for a friend.
None of it is written by a model: it is read off the story as it stood when it ended.
"""

from __future__ import annotations

import secrets
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

SHARE_PREFIX = "s_"
CODE_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # none that are mistaken for another
MAX_KEEPSAKE = 80


@dataclass(frozen=True)
class Stamp:
    world_id: str
    title: str
    ending_id: str
    ending_title: str
    endings_total: int
    keepsake: str
    turns: int
    created_at: float


@dataclass(frozen=True)
class Shelf:
    """One story in a player's gallery: how many of its endings they have found."""

    world_id: str
    title: str
    found: int
    total: int
    times: int


class Passport:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    # -- stamps --------------------------------------------------------------------------------

    def stamp(
        self,
        player_id: str,
        *,
        world_id: str,
        title: str,
        ending_id: str = "",
        ending_title: str = "",
        endings_total: int = 0,
        keepsake: str = "",
        turns: int = 0,
    ) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO stamps (player_id, world_id, title, ending_id, ending_title, "
                "endings_total, keepsake, turns, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (player_id, world_id, title[:120], ending_id, ending_title[:120],
                 int(endings_total), keepsake.strip()[:MAX_KEEPSAKE], int(turns),
                 self.clock.now()),
            )  # fmt: skip

    def stamps(self, player_id: str, limit: int = 50) -> list[Stamp]:
        rows = self.db.query(
            "SELECT * FROM stamps WHERE player_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (player_id, limit),
        )
        return [
            Stamp(r["world_id"], r["title"], r["ending_id"], r["ending_title"],
                  int(r["endings_total"]), r["keepsake"], int(r["turns"]), r["created_at"])
            for r in rows
        ]  # fmt: skip

    def gallery(
        self, player_id: str, today: Mapping[str, Collection[str]] | None = None
    ) -> list[Shelf]:
        """Each story a player has finished, with how many of its endings they have found.
        A story they made themselves is one of a kind, and listed by its own title.

        ``today`` names, for a story on the shelf, the endings its plan has now. A plan is
        written again now and then. An ending found under an earlier one stays a stamp in
        the passport, and is not one of the endings there are to find in the story as it
        is told today: for a story named there the count is of today's endings alone,
        and it is nought for a story finished only as it was told before.
        """
        rows = self.db.query(
            "SELECT world_id, MAX(title) AS title, MAX(endings_total) AS total, "
            "COUNT(*) AS times, MAX(created_at) AS last "
            "FROM stamps WHERE player_id = ? GROUP BY world_id ORDER BY last DESC",
            (player_id,),
        )
        shelves = []
        for r in rows:
            ids = self.found(player_id, r["world_id"])
            now = (today or {}).get(r["world_id"])
            if now:
                found, total = len(ids & set(now)), len(now)
            else:
                found, total = len(ids), max(int(r["total"]), len(ids))
            shelves.append(Shelf(r["world_id"], r["title"], found, total, int(r["times"])))
        return shelves

    def found(self, player_id: str, world_id: str) -> set[str]:
        """The endings of one story this player has ever reached, by their hidden ids."""
        rows = self.db.query(
            "SELECT DISTINCT ending_id FROM stamps WHERE player_id = ? AND world_id = ?",
            (player_id, world_id),
        )
        return {str(r["ending_id"]) for r in rows}

    def keepsakes(self, player_id: str, limit: int = 5) -> list[tuple[str, str]]:
        """The newest keepsakes, each with the story it came from."""
        rows = self.db.query(
            "SELECT keepsake, title FROM stamps WHERE player_id = ? AND keepsake != '' "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (player_id, limit),
        )
        return [(str(r["keepsake"]), str(r["title"])) for r in rows]

    # -- share codes ---------------------------------------------------------------------------

    def share(self, player_id: str | None, world_id: str) -> str:
        """The start code for a player's card for a story. The same card twice has the
        same code."""
        if player_id:
            row = self.db.query_one(
                "SELECT code FROM shares WHERE player_id = ? AND world_id = ?",
                (player_id, world_id),
            )
            if row is not None:
                return str(row["code"])
        code = SHARE_PREFIX + "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO shares (code, player_id, world_id, created_at) VALUES (?, ?, ?, ?)",
                (code, player_id, world_id, self.clock.now()),
            )
        return code

    def shared(self, code: str) -> tuple[str | None, str] | None:
        """Whose card a start code is from and which story it opens, if it is one."""
        if not code.startswith(SHARE_PREFIX):
            return None
        row = self.db.query_one("SELECT player_id, world_id FROM shares WHERE code = ?", (code,))
        return (row["player_id"], str(row["world_id"])) if row else None

    # -- leaving -------------------------------------------------------------------------------

    def forget_player(self, player_id: str) -> None:
        """A deleted account's stamps go. Its cards stop saying whose they were, and still
        open the story for whoever holds one."""
        with self.db.tx() as conn:
            conn.execute("DELETE FROM stamps WHERE player_id = ?", (player_id,))
            conn.execute("UPDATE shares SET player_id = NULL WHERE player_id = ?", (player_id,))
