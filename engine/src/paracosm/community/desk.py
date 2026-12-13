"""The desk: everything a player tells the maker, and every answer the maker gives.

Feedback, a reported scene, a support question, a payment question, a safety flag: each is
one item. The maker sees it with its context and answers in their own words; the answer
goes back to the player inside the game. Payment and safety items carry a deadline, and
are the two kinds that must never go unanswered.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.ids import DESK, new_id
from paracosm.store.db import MainDB

KINDS = ("feedback", "rating", "report", "support", "payment", "safety")
ANSWER_WITHIN_HOURS = {"payment": 48.0, "safety": 24.0, "support": 72.0}
MAX_NOTE = 2000
DESK_NOTIFY_JOB = "desk_notify"  # the job that shows a new item to the maker
DESK_DELIVER_JOB = "desk_deliver"  # the job that shows the maker's answers to their players
KEEP_DAYS_AFTER_LAST_WORD = 365


@dataclass(frozen=True)
class DeskItem:
    id: str
    created_at: float
    updated_at: float
    player_id: str | None
    table_id: str | None
    kind: str
    status: str
    text: str
    context: dict[str, Any]
    tags: str
    due_at: float | None
    desk_ref: str | None


@dataclass(frozen=True)
class DeskReply:
    id: int
    item: DeskItem
    author: str
    text: str


def _item(row: Any) -> DeskItem:
    return DeskItem(
        id=row["id"], created_at=row["created_at"], updated_at=row["updated_at"],
        player_id=row["player_id"], table_id=row["table_id"], kind=row["kind"],
        status=row["status"], text=row["text"], context=json.loads(row["context"] or "{}"),
        tags=row["tags"], due_at=row["due_at"], desk_ref=row["desk_ref"],
    )  # fmt: skip


class Desk:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def open(
        self,
        kind: str,
        *,
        player_id: str | None,
        table_id: str | None,
        text: str = "",
        context: Mapping[str, Any] | None = None,
    ) -> DeskItem:
        if kind not in KINDS:
            raise ValueError(f"unknown desk item kind: {kind}")
        now = self.clock.now()
        hours = ANSWER_WITHIN_HOURS.get(kind)
        item_id = new_id(DESK)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO desk_items (id, created_at, updated_at, player_id, table_id, kind, "
                "text, context, due_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item_id, now, now, player_id, table_id, kind, text.strip()[:MAX_NOTE],
                    json.dumps(dict(context or {}), ensure_ascii=False),
                    now + hours * 3600 if hours else None,
                ),
            )  # fmt: skip
        item = self.get(item_id)
        assert item is not None
        return item

    def get(self, item_id: str) -> DeskItem | None:
        row = self.db.query_one("SELECT * FROM desk_items WHERE id = ?", (item_id,))
        return _item(row) if row else None

    def find(self, prefix: str) -> DeskItem | None:
        """An item by its id or by the first few characters of it, as a person would type."""
        rows = self.db.query(
            "SELECT * FROM desk_items WHERE id = ? OR id LIKE ? LIMIT 2",
            (prefix, f"{DESK}_{prefix.removeprefix(DESK + '_')}%"),
        )
        return _item(rows[0]) if len(rows) == 1 else None

    def by_ref(self, ref: str) -> DeskItem | None:
        row = self.db.query_one("SELECT * FROM desk_items WHERE desk_ref = ?", (ref,))
        return _item(row) if row else None

    def set_ref(self, item_id: str, ref: str) -> None:
        with self.db.tx() as conn:
            conn.execute("UPDATE desk_items SET desk_ref = ? WHERE id = ?", (ref, item_id))

    def items(self, status: str | None = "open", limit: int = 50) -> list[DeskItem]:
        """Items for the maker to read: those with a deadline first, then oldest first."""
        where, params = ("WHERE status = ?", (status,)) if status else ("", ())
        rows = self.db.query(
            f"SELECT * FROM desk_items {where} ORDER BY due_at IS NULL, due_at, created_at LIMIT ?",
            (*params, limit),
        )
        return [_item(row) for row in rows]

    def overdue(self) -> list[DeskItem]:
        rows = self.db.query(
            "SELECT * FROM desk_items WHERE status = 'open' AND due_at IS NOT NULL AND due_at < ? "
            "ORDER BY due_at",
            (self.clock.now(),),
        )
        return [_item(row) for row in rows]

    def add_note(self, item_id: str, text: str) -> None:
        """A player adds to something they already sent."""
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO desk_replies (item_id, ts, author, text, delivered_at) "
                "VALUES (?, ?, 'player', ?, ?)",
                (item_id, now, text.strip()[:MAX_NOTE], now),
            )
            conn.execute(
                "UPDATE desk_items SET status = 'open', updated_at = ? WHERE id = ?", (now, item_id)
            )

    def reply(self, item_id: str, text: str) -> int:
        """The maker answers. The answer waits here until it has been shown to the player."""
        if not text.strip():
            raise ValueError("an answer needs words")
        now = self.clock.now()
        with self.db.tx() as conn:
            cursor = conn.execute(
                "INSERT INTO desk_replies (item_id, ts, author, text) VALUES (?, ?, 'maker', ?)",
                (item_id, now, text.strip()[:MAX_NOTE]),
            )
            conn.execute(
                "UPDATE desk_items SET status = 'answered', updated_at = ? WHERE id = ?",
                (now, item_id),
            )
        return int(cursor.lastrowid or 0)

    def undelivered(self, table_id: str | None = None) -> list[DeskReply]:
        """Answers the maker has written that the player has not been shown yet."""
        sql = (
            "SELECT r.id AS reply_id, r.author, r.text AS reply_text, i.* FROM desk_replies r "
            "JOIN desk_items i ON i.id = r.item_id "
            "WHERE r.delivered_at IS NULL AND r.author = 'maker'"
        )
        params: tuple[Any, ...] = ()
        if table_id is not None:
            sql += " AND i.table_id = ?"
            params = (table_id,)
        rows = self.db.query(sql + " ORDER BY r.id", params)
        return [
            DeskReply(row["reply_id"], _item(row), row["author"], row["reply_text"]) for row in rows
        ]

    def waiting(self, reply_id: int) -> bool:
        """Whether an answer is still to be shown. Asked just before showing it, so that
        an answer queued twice is shown once."""
        found = self.db.scalar(
            "SELECT 1 FROM desk_replies WHERE id = ? AND delivered_at IS NULL", (reply_id,)
        )
        return found is not None

    def mark_delivered(self, reply_id: int) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE desk_replies SET delivered_at = ? WHERE id = ? AND delivered_at IS NULL",
                (self.clock.now(), reply_id),
            )

    def thread(self, item_id: str) -> list[tuple[str, str]]:
        rows = self.db.query(
            "SELECT author, text FROM desk_replies WHERE item_id = ? ORDER BY id", (item_id,)
        )
        return [(row["author"], row["text"]) for row in rows]

    def close(self, item_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE desk_items SET status = 'closed', updated_at = ? WHERE id = ?",
                (self.clock.now(), item_id),
            )

    def tag(self, item_id: str, tag: str) -> None:
        item = self.get(item_id)
        if item is None:
            return
        tags = [t for t in item.tags.split(",") if t]
        clean = "".join(ch for ch in tag.lower() if ch.isalnum() or ch in "-_")[:24]
        if clean and clean not in tags:
            tags.append(clean)
        with self.db.tx() as conn:
            conn.execute("UPDATE desk_items SET tags = ? WHERE id = ?", (",".join(tags), item_id))

    def forget_player(self, player_id: str) -> int:
        """Delete everything a player ever sent the desk, and the answers to it."""
        with self.db.tx() as conn:
            conn.execute(
                "DELETE FROM desk_replies WHERE item_id IN "
                "(SELECT id FROM desk_items WHERE player_id = ?)",
                (player_id,),
            )
            cursor = conn.execute("DELETE FROM desk_items WHERE player_id = ?", (player_id,))
        return int(cursor.rowcount or 0)

    def purge_old(self) -> int:
        """Drop items nobody has added a word to for a year."""
        cutoff = self.clock.now() - KEEP_DAYS_AFTER_LAST_WORD * 86_400
        with self.db.tx() as conn:
            conn.execute(
                "DELETE FROM desk_replies WHERE item_id IN "
                "(SELECT id FROM desk_items WHERE updated_at < ?)",
                (cutoff,),
            )
            cursor = conn.execute("DELETE FROM desk_items WHERE updated_at < ?", (cutoff,))
        return int(cursor.rowcount or 0)
