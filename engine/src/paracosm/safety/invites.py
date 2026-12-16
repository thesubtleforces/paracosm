"""Invitations: a link that lets its holder in while the doors are closed.

The maker makes an invite, for one person or a few, and sends the link. Whoever opens the
bot through it is put on the allowlist. A used-up or revoked invite lets nobody else in,
and takes nothing back from those it already admitted.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB

PREFIX = "inv-"
MAX_USES = 500


@dataclass(frozen=True)
class Invite:
    code: str
    uses_left: int
    used: int
    note: str
    revoked: bool

    @property
    def payload(self) -> str:
        """What follows ``?start=`` in the link."""
        return PREFIX + self.code


class Invites:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    def new(self, uses: int = 1, note: str = "") -> Invite:
        uses = max(1, min(MAX_USES, int(uses)))
        code = secrets.token_hex(5)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO invites (code, uses_left, note, created_at) VALUES (?, ?, ?, ?)",
                (code, uses, note or None, self.clock.now()),
            )
        return Invite(code, uses, 0, note, False)

    def redeem(self, payload: str, player_id: str) -> bool:
        """Use an invite for one player. True if they are invited through it, now or
        already: opening the same link twice does not spend it twice."""
        if not payload.startswith(PREFIX):
            return False
        code = payload[len(PREFIX) :]
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT uses_left, revoked_at FROM invites WHERE code = ?", (code,)
            ).fetchone()
            if row is None:
                return False
            used = conn.execute(
                "SELECT 1 FROM invite_uses WHERE code = ? AND player_id = ?", (code, player_id)
            ).fetchone()
            if used:
                return True
            if row["revoked_at"] is not None or int(row["uses_left"]) <= 0:
                return False
            conn.execute(
                "INSERT INTO invite_uses (code, player_id, used_at) VALUES (?, ?, ?)",
                (code, player_id, self.clock.now()),
            )
            conn.execute("UPDATE invites SET uses_left = uses_left - 1 WHERE code = ?", (code,))
        return True

    def good(self, payload: str) -> bool:
        """Whether an invitation could still let someone new in. Nothing is spent."""
        if not payload.startswith(PREFIX):
            return False
        row = self.db.query_one(
            "SELECT uses_left, revoked_at FROM invites WHERE code = ?", (payload[len(PREFIX) :],)
        )
        return row is not None and row["revoked_at"] is None and int(row["uses_left"]) > 0

    def revoke(self, code: str) -> bool:
        code = code[len(PREFIX) :] if code.startswith(PREFIX) else code
        with self.db.tx() as conn:
            cursor = conn.execute(
                "UPDATE invites SET revoked_at = ? WHERE code = ? AND revoked_at IS NULL",
                (self.clock.now(), code),
            )
        return cursor.rowcount > 0

    def all(self) -> list[Invite]:
        rows = self.db.query(
            "SELECT i.*, (SELECT COUNT(*) FROM invite_uses u WHERE u.code = i.code) AS used "
            "FROM invites i ORDER BY i.created_at"
        )
        return [
            Invite(r["code"], int(r["uses_left"]), int(r["used"]), r["note"] or "",
                   r["revoked_at"] is not None)
            for r in rows
        ]  # fmt: skip
