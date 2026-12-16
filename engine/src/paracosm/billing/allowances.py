"""What a player has used, and what they have bought one of and not used yet.

Every use is one row with a key of its own, so that a turn replayed after a crash is
counted once. How much a plan allows is not known here: this only counts.
"""

from __future__ import annotations

from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.store.db import MainDB


@dataclass(frozen=True)
class Credit:
    """One thing bought on its own (a chronicle, a walk inside a scene), waiting to be used."""

    id: str
    player_id: str
    what: str
    created_at: float
    used_at: float | None
    used_for: str | None
    revoked_at: float | None

    @property
    def unused(self) -> bool:
        return self.used_at is None and self.revoked_at is None


class Allowances:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    # -- counting ----------------------------------------------------------------------------

    def use(self, player_id: str, what: str, n: int = 1, *, idem: str) -> bool:
        """Count a use. Returns False when this very use was already counted."""
        if n <= 0:
            return False
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO allowance_use (idem, player_id, what, n, at) "
                "VALUES (?, ?, ?, ?, ?)",
                (idem, player_id, what, int(n), self.clock.now()),
            )
            return cur.rowcount == 1

    def used(self, player_id: str, what: str, since: float = 0.0) -> int:
        return int(
            self.db.scalar(
                "SELECT COALESCE(SUM(n), 0) FROM allowance_use "
                "WHERE player_id = ? AND what = ? AND at >= ?",
                (player_id, what, since),
            )
            or 0
        )

    def oldest(self, player_id: str, what: str, since: float) -> float | None:
        """When the earliest use still inside a window happened: it is the one that
        leaves the window first."""
        value = self.db.scalar(
            "SELECT MIN(at) FROM allowance_use WHERE player_id = ? AND what = ? AND at >= ?",
            (player_id, what, since),
        )
        return None if value is None else float(value)

    def forget(self, player_id: str) -> None:
        """Nothing here names a person, but a deleted account's counts serve no one."""
        with self.db.tx() as conn:
            conn.execute("DELETE FROM allowance_use WHERE player_id = ?", (player_id,))
            conn.execute(
                "DELETE FROM credits WHERE player_id = ? AND used_at IS NULL", (player_id,)
            )

    # -- things bought one at a time -------------------------------------------------------------

    def add_credit(self, credit_id: str, player_id: str, what: str) -> bool:
        """Give one credit. The id is the charge that paid for it, so it is given once."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO credits (id, player_id, what, created_at) "
                "VALUES (?, ?, ?, ?)",
                (credit_id, player_id, what, self.clock.now()),
            )
            return cur.rowcount == 1

    def credits(self, player_id: str, what: str | None = None) -> list[Credit]:
        sql = "SELECT * FROM credits WHERE player_id = ?"
        params: list[object] = [player_id]
        if what is not None:
            sql += " AND what = ?"
            params.append(what)
        rows = self.db.query(sql + " ORDER BY created_at, id", params)
        return [
            Credit(r["id"], r["player_id"], r["what"], r["created_at"], r["used_at"],
                   r["used_for"], r["revoked_at"])
            for r in rows
        ]  # fmt: skip

    def unused(self, player_id: str, what: str) -> int:
        return sum(1 for credit in self.credits(player_id, what) if credit.unused)

    def spend_credit(self, player_id: str, what: str, used_for: str) -> str | None:
        """Use the oldest unused credit for something. Asking again for the same thing
        returns the credit it already took. None when there is nothing to spend."""
        with self.db.tx() as conn:
            taken = conn.execute(
                "SELECT id FROM credits WHERE player_id = ? AND what = ? AND used_for = ?",
                (player_id, what, used_for),
            ).fetchone()
            if taken is not None:
                return str(taken["id"])
            row = conn.execute(
                "SELECT id FROM credits WHERE player_id = ? AND what = ? AND used_at IS NULL "
                "AND revoked_at IS NULL ORDER BY created_at, id LIMIT 1",
                (player_id, what),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE credits SET used_at = ?, used_for = ? WHERE id = ?",
                (self.clock.now(), used_for, row["id"]),
            )
            return str(row["id"])

    def revoke_credit(self, credit_id: str) -> bool:
        """Take back a credit that has not been used (its payment was refunded). Returns
        False when it was already spent: what was made with it stays made."""
        with self.db.tx() as conn:
            cur = conn.execute(
                "UPDATE credits SET revoked_at = ? WHERE id = ? AND used_at IS NULL "
                "AND revoked_at IS NULL",
                (self.clock.now(), credit_id),
            )
            return cur.rowcount == 1
