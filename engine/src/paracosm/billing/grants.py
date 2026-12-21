"""Grants: what a player has been given, by whom, and until when.

Access is never a single "tier" field. A plan bought with Stars, a plan bought through
Apple, a Founder mark, a day pass and a complimentary month are all grants with a source,
so they can overlap, lapse and be revoked independently.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.ids import GRANT, new_id
from paracosm.store.db import MainDB

SOURCES = ("stars", "apple", "google", "founder", "gift", "comp", "pilot", "test")
# The maker playing as one plan exactly, to see it as its holder does (``paracosm playas``).
TEST = "test"
AS_VISITOR = "as:visitor"  # the kind of a test grant that is no plan at all


@dataclass(frozen=True)
class Grant:
    id: str
    player_id: str
    kind: str
    source: str
    starts_at: float
    expires_at: float | None
    meta: dict[str, Any]
    created_at: float
    revoked_at: float | None

    def active_at(self, at: float) -> bool:
        if self.revoked_at is not None and self.revoked_at <= at:
            return False
        if at < self.starts_at:
            return False
        return self.expires_at is None or at < self.expires_at


def _grant(row: sqlite3.Row) -> Grant:
    return Grant(
        id=row["id"],
        player_id=row["player_id"],
        kind=row["kind"],
        source=row["source"],
        starts_at=row["starts_at"],
        expires_at=row["expires_at"],
        meta=json.loads(row["meta"] or "{}"),
        created_at=row["created_at"],
        revoked_at=row["revoked_at"],
    )


class Grants:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def give(
        self,
        player_id: str,
        kind: str,
        source: str,
        *,
        starts_at: float | None = None,
        expires_at: float | None = None,
        meta: Mapping[str, Any] | None = None,
        grant_id: str | None = None,
    ) -> Grant:
        """Create a grant. Passing the same ``grant_id`` again changes nothing."""
        if source not in SOURCES:
            raise ValueError(f"unknown grant source: {source}")
        now = self.clock.now()
        gid = grant_id or new_id(GRANT)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO grants (id, player_id, kind, source, starts_at, "
                "expires_at, meta, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    gid,
                    player_id,
                    kind,
                    source,
                    now if starts_at is None else starts_at,
                    expires_at,
                    json.dumps(dict(meta or {}), sort_keys=True),
                    now,
                ),
            )
        grant = self.get(gid)
        assert grant is not None
        return grant

    def get(self, grant_id: str) -> Grant | None:
        row = self.db.query_one("SELECT * FROM grants WHERE id = ?", (grant_id,))
        return _grant(row) if row else None

    def all(self, player_id: str) -> list[Grant]:
        rows = self.db.query(
            "SELECT * FROM grants WHERE player_id = ? ORDER BY created_at, id", (player_id,)
        )
        return [_grant(r) for r in rows]

    def active(self, player_id: str, at: float | None = None) -> list[Grant]:
        moment = self.clock.now() if at is None else at
        return [g for g in self.all(player_id) if g.active_at(moment)]

    def has(self, player_id: str, kind: str, at: float | None = None) -> bool:
        return any(g.kind == kind for g in self.active(player_id, at))

    def extend(self, grant_id: str, expires_at: float | None) -> None:
        with self.db.tx() as conn:
            conn.execute("UPDATE grants SET expires_at = ? WHERE id = ?", (expires_at, grant_id))

    def amend(
        self,
        grant_id: str,
        *,
        expires_at: float | None,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        """Move a grant's end, and optionally replace what is noted on it. A grant that had
        run out is in force again if its new end is in the future."""
        with self.db.tx() as conn:
            conn.execute("UPDATE grants SET expires_at = ? WHERE id = ?", (expires_at, grant_id))
            if meta is not None:
                conn.execute(
                    "UPDATE grants SET meta = ? WHERE id = ?",
                    (json.dumps(dict(meta), sort_keys=True), grant_id),
                )

    def revoke(self, grant_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE grants SET revoked_at = COALESCE(revoked_at, ?) WHERE id = ?",
                (self.clock.now(), grant_id),
            )

    def restore(self, grant_id: str) -> None:
        """Undo a revoke: the refund that ended it was itself undone."""
        with self.db.tx() as conn:
            conn.execute("UPDATE grants SET revoked_at = NULL WHERE id = ?", (grant_id,))
