"""The board: what is being worked on, what players asked for, and what was decided against.

A suggestion box swallows what is put in it. The board is the opposite: every idea that
becomes an item is in one of five columns that anyone can read, the people who asked for
it and voted for it are remembered, and when it ships each of them is told, once.

    now          being worked on
    next         decided, not yet begun
    considering  asked for, and open to votes
    shipped      done
    declined     not going to happen, with the reason said

The board never shows a date. A date is a promise, and one person cannot keep many.
"""

from __future__ import annotations

from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.events import EventLog
from paracosm.ids import new_id
from paracosm.store.db import MainDB

BOARD = "bd"
COLUMNS = ("now", "next", "considering", "shipped", "declined")
VOTABLE = ("next", "considering")
MAX_TITLE, MAX_BODY, MAX_REASON = 80, 600, 400
ASKED, VOTE, PICK = "asked", "vote", "pick"


class BoardError(ValueError):
    """Something the board cannot do, said in words fit for the maker."""


@dataclass(frozen=True)
class BoardItem:
    id: str
    title: str
    body: str
    status: str
    reason: str
    pick: bool
    created_at: float
    updated_at: float
    shipped_at: float | None
    votes: int = 0  # everyone who asked for it or voted for it, counted once each


class Board:
    def __init__(self, db: MainDB, clock: Clock | None = None, events: EventLog | None = None):
        self.db = db
        self.clock = clock or SystemClock()
        self.events = events

    # -- reading -------------------------------------------------------------------------------

    def _item(self, row: object) -> BoardItem:
        r = dict(row)  # type: ignore[call-overload]
        return BoardItem(
            id=r["id"], title=r["title"], body=r["body"], status=r["status"],
            reason=r["reason"] or "", pick=bool(r["pick"]), created_at=r["created_at"],
            updated_at=r["updated_at"], shipped_at=r["shipped_at"], votes=int(r.get("votes") or 0),
        )  # fmt: skip

    _SELECT = (
        "SELECT i.*, (SELECT COUNT(DISTINCT v.player_id) FROM board_voices v "
        "WHERE v.item_id = i.id AND v.kind IN ('asked', 'vote')) AS votes FROM board_items i"
    )

    def get(self, item_id: str) -> BoardItem | None:
        row = self.db.query_one(self._SELECT + " WHERE i.id = ?", (item_id,))
        return self._item(row) if row else None

    def find(self, prefix: str) -> BoardItem | None:
        """An item by its id, the start of its id, or its exact title."""
        prefix = prefix.strip()
        if not prefix:
            return None
        rows = self.db.query(
            self._SELECT + " WHERE i.id = ? OR i.id LIKE ? OR lower(i.title) = lower(?)",
            (prefix, f"{prefix}%" if prefix.startswith(BOARD) else "\x00", prefix),
        )
        return self._item(rows[0]) if len(rows) == 1 else None

    def items(self, status: str | None = None) -> list[BoardItem]:
        """The board, most wanted first within each column."""
        where = " WHERE i.status = ?" if status else ""
        rows = self.db.query(
            self._SELECT + where + " ORDER BY votes DESC, i.created_at", (status,) if status else ()
        )
        return [self._item(r) for r in rows]

    def voices(self, item_id: str) -> list[tuple[str, str]]:
        """Everyone behind an item: (player, "asked" or "vote"), the askers first."""
        rows = self.db.query(
            "SELECT player_id, MIN(kind) AS kind FROM board_voices "
            "WHERE item_id = ? AND kind IN ('asked', 'vote') GROUP BY player_id "
            "ORDER BY kind, MIN(created_at)",
            (item_id,),
        )
        return [(str(r["player_id"]), str(r["kind"])) for r in rows]

    def voted(self, player_id: str) -> set[str]:
        rows = self.db.query(
            "SELECT item_id FROM board_voices WHERE player_id = ? AND kind IN ('asked', 'vote')",
            (player_id,),
        )
        return {str(r["item_id"]) for r in rows}

    def credited(self, item_id: str) -> list[str]:
        """The players who said they may be named for an item, in the order they joined it."""
        rows = self.db.query(
            "SELECT player_id FROM board_voices WHERE item_id = ? AND kind IN ('asked', 'vote') "
            "GROUP BY player_id HAVING MAX(credit) = 1 ORDER BY MIN(created_at)",
            (item_id,),
        )
        return [str(r["player_id"]) for r in rows]

    # -- the maker's side ------------------------------------------------------------------------

    def add(
        self,
        title: str,
        body: str = "",
        *,
        status: str = "considering",
        asked_by: str | None = None,
    ) -> BoardItem:
        title = " ".join(title.split())[:MAX_TITLE]
        if not title:
            raise BoardError("an item needs a title")
        if status not in COLUMNS or status == "shipped":
            raise BoardError(f"an item begins in one of: {', '.join(COLUMNS[:3])}, declined")
        item_id, now = new_id(BOARD), self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO board_items (id, title, body, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (item_id, title, body.strip()[:MAX_BODY], status, now, now),
            )
        if asked_by:
            self.voice(item_id, asked_by, ASKED)
        item = self.get(item_id)
        assert item is not None
        return item

    def retitle(self, item_id: str, title: str, body: str | None = None) -> None:
        title = " ".join(title.split())[:MAX_TITLE]
        if not title:
            raise BoardError("an item needs a title")
        new_body = None if body is None else body.strip()[:MAX_BODY]
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE board_items SET title = ?, body = COALESCE(?, body), updated_at = ? "
                "WHERE id = ?",
                (title, new_body, self.clock.now(), item_id),
            )  # fmt: skip

    def move(self, item_id: str, status: str, reason: str = "") -> BoardItem:
        """Put an item in another column. Declining one needs the reason said."""
        item = self.get(item_id)
        if item is None:
            raise BoardError("there is no such item")
        if status not in COLUMNS:
            raise BoardError(f"the columns are: {', '.join(COLUMNS)}")
        if status == "shipped":
            raise BoardError("shipping an item tells everyone who asked: use ship")
        if item.status == "shipped":
            raise BoardError("a shipped item stays shipped")
        reason = reason.strip()[:MAX_REASON]
        if status == "declined" and not reason:
            raise BoardError("declining an item needs the reason: people asked for it")
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE board_items SET status = ?, reason = ?, updated_at = ? WHERE id = ?",
                (status, reason or None, self.clock.now(), item_id),
            )
        moved = self.get(item_id)
        assert moved is not None
        return moved

    def ship(self, item_id: str, note: str = "") -> tuple[BoardItem, list[tuple[str, str]]]:
        """Mark an item done. Returns it and everyone to tell, each once: the first call
        returns them all, and calling again returns nobody."""
        item = self.get(item_id)
        if item is None:
            raise BoardError("there is no such item")
        if item.status == "declined":
            raise BoardError("a declined item cannot ship: move it back first")
        if item.status == "shipped":
            return item, []
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE board_items SET status = 'shipped', reason = ?, shipped_at = ?, "
                "updated_at = ? WHERE id = ? AND status != 'shipped'",
                (note.strip()[:MAX_REASON] or None, now, now, item_id),
            )
        shipped = self.get(item_id)
        assert shipped is not None
        if self.events is not None:
            self.events.log("board.shipped", item=item_id, voices=shipped.votes)
        return shipped, self.voices(item_id)

    def remove(self, item_id: str) -> None:
        """Take an item off the board altogether (a mistake, a duplicate)."""
        with self.db.tx() as conn:
            conn.execute("DELETE FROM board_voices WHERE item_id = ?", (item_id,))
            conn.execute("DELETE FROM board_items WHERE id = ?", (item_id,))

    def set_pick(self, item_id: str, on: bool) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE board_items SET pick = ?, updated_at = ? WHERE id = ?",
                (1 if on else 0, self.clock.now(), item_id),
            )

    # -- the players' side -----------------------------------------------------------------------

    def voice(self, item_id: str, player_id: str, kind: str = VOTE) -> bool:
        """Add a player's voice to an item. True the first time, False if it was there."""
        with self.db.tx() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO board_voices (item_id, player_id, kind, created_at) "
                "VALUES (?, ?, ?, ?)",
                (item_id, player_id, kind, self.clock.now()),
            )
            return cursor.rowcount > 0

    def vote(self, item_id: str, player_id: str) -> str:
        """One vote for each item, for an item that is still open to them.
        Returns "voted", "already", "closed" or "gone"."""
        item = self.get(item_id)
        if item is None:
            return "gone"
        if item.status not in VOTABLE:
            return "closed"
        if item_id in self.voted(player_id):
            return "already"
        self.voice(item_id, player_id, VOTE)
        if self.events is not None:
            self.events.log("board.voted", player_id=player_id, item=item_id)
        return "voted"

    def credit(self, item_id: str, player_id: str, yes: bool = True) -> None:
        """Whether a player may be named for an item they asked or voted for."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE board_voices SET credit = ? WHERE item_id = ? AND player_id = ?",
                (1 if yes else 0, item_id, player_id),
            )

    # -- the Founders' Pick: one voice each a month, among what the maker says can be done ------

    def pickable(self) -> list[BoardItem]:
        return [i for i in self.items() if i.pick and i.status in VOTABLE]

    def pick(self, item_id: str, player_id: str, since: float) -> str:
        """A Founder's pick for the month that began at ``since``. Picking again moves it.
        Returns "picked", "moved" or "closed"."""
        if item_id not in {i.id for i in self.pickable()}:
            return "closed"
        with self.db.tx() as conn:
            had = conn.execute(
                "DELETE FROM board_voices WHERE player_id = ? AND kind = 'pick' "
                "AND created_at >= ?",
                (player_id, since),
            ).rowcount
            conn.execute(
                "INSERT OR REPLACE INTO board_voices (item_id, player_id, kind, created_at) "
                "VALUES (?, ?, 'pick', ?)",
                (item_id, player_id, self.clock.now()),
            )
        return "moved" if had else "picked"

    def picks(self, since: float) -> list[tuple[BoardItem, int]]:
        """This month's picks, most picked first."""
        rows = self.db.query(
            "SELECT item_id, COUNT(*) AS n FROM board_voices WHERE kind = 'pick' "
            "AND created_at >= ? GROUP BY item_id ORDER BY n DESC, MIN(created_at)",
            (since,),
        )
        found = [(self.get(str(r["item_id"])), int(r["n"])) for r in rows]
        return [(item, n) for item, n in found if item is not None]

    # -- leaving -------------------------------------------------------------------------------

    def forget_player(self, player_id: str) -> int:
        """A deleted account's voices go with it. The items stay: they are the maker's."""
        with self.db.tx() as conn:
            return conn.execute(
                "DELETE FROM board_voices WHERE player_id = ?", (player_id,)
            ).rowcount
