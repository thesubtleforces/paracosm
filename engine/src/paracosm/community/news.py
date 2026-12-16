"""The news: the maker's dev log, inside the game.

One list, three kinds of entry: a post the maker wrote, a line for each thing that shipped,
and a note sent to the players who asked for notes. `/news` shows the newest. Nothing here
leaves the game on its own: sending an entry to a channel or a webhook is a command the
maker runs, with ``--yes``, every time.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.community.board import Board
from paracosm.ids import new_id
from paracosm.store.db import MainDB

NEWS = "nw"
KINDS = ("post", "shipped", "note")
MAX_TITLE, MAX_BODY = 100, 3000
WEEK = 7 * 86_400.0


@dataclass(frozen=True)
class NewsItem:
    id: str
    kind: str
    title: str
    body: str
    created_at: float
    published_at: float | None


class News:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def _item(self, row: object) -> NewsItem:
        r = dict(row)  # type: ignore[call-overload]
        return NewsItem(r["id"], r["kind"], r["title"], r["body"], r["created_at"],
                        r["published_at"])  # fmt: skip

    def post(self, title: str, body: str = "", kind: str = "post") -> NewsItem:
        if kind not in KINDS:
            raise ValueError(f"unknown kind of news: {kind}")
        title = " ".join(title.split())[:MAX_TITLE]
        if not title:
            raise ValueError("a news entry needs a title")
        item_id, now = new_id(NEWS), self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO news (id, kind, title, body, created_at) VALUES (?, ?, ?, ?, ?)",
                (item_id, kind, title, body.strip()[:MAX_BODY], now),
            )
        return NewsItem(item_id, kind, title, body.strip()[:MAX_BODY], now, None)

    def get(self, item_id: str) -> NewsItem | None:
        row = self.db.query_one(
            "SELECT * FROM news WHERE id = ? OR id LIKE ?",
            (item_id, f"{item_id}%" if item_id.startswith(NEWS) else "\x00"),
        )
        return self._item(row) if row else None

    def latest(self, limit: int = 5, kinds: Sequence[str] = ("post", "shipped")) -> list[NewsItem]:
        marks = ", ".join("?" for _ in kinds)
        rows = self.db.query(
            f"SELECT * FROM news WHERE kind IN ({marks}) ORDER BY created_at DESC LIMIT ?",
            (*kinds, limit),
        )
        return [self._item(r) for r in rows]

    def mark_published(self, item_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE news SET published_at = COALESCE(published_at, ?) WHERE id = ?",
                (self.clock.now(), item_id),
            )

    def weekly_draft(self, board: Board, *, players: int = 0, endings: int = 0) -> str:
        """A first draft of the week's "asked, shipped, next" post, from the board. It is a
        list of facts in a fixed order, for the maker to rewrite in their own voice."""
        since = self.clock.now() - WEEK
        items = board.items()
        shipped = [i for i in items if i.status == "shipped" and (i.shipped_at or 0) >= since]
        asked = [i for i in items if i.status == "considering" and i.created_at >= since]
        wanted = [i for i in items if i.status == "considering" and i.votes][:3]
        lines = ["DRAFT: rewrite this in your own words before it goes anywhere.", ""]
        lines.append("Shipped this week")
        lines.extend(
            [f"- {i.title}" + (f" ({i.votes} asked for it)" if i.votes else "") for i in shipped]
            or ["- nothing this week"]
        )
        lines.extend(["", "Asked for this week"])
        lines.extend([f"- {i.title}" for i in asked] or ["- nothing new"])
        lines.extend(["", "Most wanted"])
        lines.extend([f"- {i.title}: {i.votes}" for i in wanted] or ["- no votes yet"])
        lines.extend(["", "Now"])
        lines.extend([f"- {i.title}" for i in items if i.status == "now"] or ["- (nothing listed)"])
        lines.extend(["", "Next"])
        lines.extend(
            [f"- {i.title}" for i in items if i.status == "next"] or ["- (nothing listed)"]
        )
        if players or endings:
            lines.extend(
                ["", f"This week: {players} people played, {endings} stories reached an ending."]
            )
        return "\n".join(lines)
