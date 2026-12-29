"""The fixed list of events the funnel is measured in, and the log they are written to.

Events are kept in our own store. Nothing here is sent to a third party. A new event is
added to this list on purpose, never by typing a new name somewhere.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from paracosm import journal
from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

EVENTS: frozenset[str] = frozenset(
    {
        # arrival
        "player.created",
        "player.age_confirmed",
        "player.deleted",
        "player.linked",
        "access.denied",
        "access.waitlisted",
        "access.admitted",
        # play
        "story.started",
        "story.scene1_shown",
        "story.turn3_reached",
        "story.goal_stated",
        "story.chapter_closed",
        "story.ended",
        "story.continued",
        "turn.accepted",
        "turn.committed",
        "turn.delivered",
        "turn.duplicate",
        "turn.stale_button",
        "turn.refused",
        "turn.fallback",
        "model.reasoned",
        "turn.truncated",
        "turn.invalid_output",
        "turn.decision_unclear",
        "turn.over_budget",
        "turn.failed",
        # money
        "offer.shown",
        "offer.tapped",
        "purchase.started",
        "purchase.refused",
        "purchase.completed",
        "purchase.refunded",
        "subscription.renewed",
        "subscription.failed",
        "subscription.lapsed",
        "subscription.cancelled",
        "allowance.reached",
        # listening
        "feedback.rating",
        "feedback.note",
        "report.turn",
        "board.vote",
        # safety
        "safety.hardline",
        "safety.crisis",
        "safety.minor",
        "safety.restricted",
        "safety.x_card",
        # A hero was asked for after a real person or another story's character, and the
        # game made one of its own: which of the two, and never the sentence or the name.
        "hero.borrowed",
        "hero.preys",
        # media
        "media.requested",
        "media.delivered",
        "media.failed",
        "media.skipped",
        # spread
        "share.card_made",
        "share.start_code_used",
        "table.hosted",
        "table.joined",
        "table.left",
        "table.deleted",
        # operations
        "budget.threshold",
        "budget.exhausted",
        "alarm.raised",
        "ops.switch",
        "ops.started",
        "ops.recovered_turn",
        "ops.reconciled",
        "ops.outage_credit",
        "store.notice",
        "push.sent",
        "push.failed",
        "push.dropped",
        "board.added",
        "board.voted",
        "board.shipped",
        "note.sent",
        "jam.entered",
        "jam.voted",
        "media.shown",
        "media.refused",
        # scenes stepped into
        "walk.asked",
        "walk.ready",
        "walk.opened",
        "walk.entered",
        "walk.started",
        "walk.acted",
        "walk.clip",
        "walk.ended",
        "walk.failed",
        "walk.refused",
        "walk.orphan",
    }
)


class UnknownEvent(ValueError):
    pass


class EventLog:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def log(
        self,
        name: str,
        *,
        player_id: str | None = None,
        table_id: str | None = None,
        idem: str | None = None,
        **props: Any,
    ) -> bool:
        """Write an event. Returns False when ``idem`` shows it was already written."""
        if name not in EVENTS:
            raise UnknownEvent(name)
        try:
            with self.db.tx() as conn:
                conn.execute(
                    "INSERT INTO events (ts, name, player_id, table_id, props, idem) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        self.clock.now(),
                        name,
                        player_id,
                        table_id,
                        json.dumps(props, ensure_ascii=False, sort_keys=True, default=str),
                        idem,
                    ),
                )
        except sqlite3.IntegrityError:
            if idem is None:
                raise
            return False
        # What went wrong is also said where the maker looks first: the service's log.
        journal.note(name, props, table_id, player_id)
        return True

    def count(self, name: str, *, since: float = 0.0, player_id: str | None = None) -> int:
        sql = "SELECT COUNT(*) FROM events WHERE name = ? AND ts >= ?"
        params: list[Any] = [name, since]
        if player_id is not None:
            sql += " AND player_id = ?"
            params.append(player_id)
        return int(self.db.scalar(sql, params) or 0)

    def recent(self, name: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if name is None:
            rows = self.db.query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self.db.query(
                "SELECT * FROM events WHERE name = ? ORDER BY id DESC LIMIT ?", (name, limit)
            )
        return [
            {
                "ts": r["ts"],
                "name": r["name"],
                "player_id": r["player_id"],
                "table_id": r["table_id"],
                "props": json.loads(r["props"]),
            }
            for r in rows
        ]
