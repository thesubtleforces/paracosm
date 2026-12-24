"""Players, tables and the allowlist.

A platform id (a Telegram user id, a chat id, a device id) is looked up here and turned
into an internal id. Everything downstream uses only the internal id, which is why a
second platform is an adapter and not a rewrite.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from paracosm.clock import Clock, SystemClock
from paracosm.ids import PLAYER, TABLE, new_id, require_id
from paracosm.store.db import MainDB

MAX_DISPLAY_NAME = 40
TABLE_KINDS = ("private", "group", "app")
PLAYER_STATUSES = ("active", "restricted", "blocked")

_WS_RE = re.compile(r"\s+")


def clean_display_name(name: str | None) -> str | None:
    """Make a stranger's display name safe to store and to show.

    Control and formatting characters are dropped, whitespace is collapsed and the result
    is length-capped. Escaping for HTML or for a prompt happens where the name is used.
    """
    if not name:
        return None
    kept: list[str] = []
    for ch in unicodedata.normalize("NFKC", str(name)):
        if ch.isspace():
            kept.append(" ")  # line breaks and tabs become plain spaces
        elif unicodedata.category(ch)[0] != "C":
            kept.append(ch)
    text = _WS_RE.sub(" ", "".join(kept)).strip()
    return text[:MAX_DISPLAY_NAME] or None


@dataclass(frozen=True)
class Player:
    id: str
    created_at: float
    status: str
    age_confirmed_at: float | None
    terms_version: str | None
    rating_pref: str
    display_name: str | None
    source: str | None
    notes_opt_in: bool
    stories_finished: int

    @property
    def age_confirmed(self) -> bool:
        return self.age_confirmed_at is not None


@dataclass(frozen=True)
class TableRef:
    id: str
    platform: str
    external_id: str
    kind: str
    host_player_id: str | None
    created_at: float


def _player(row: sqlite3.Row) -> Player:
    return Player(
        id=row["id"],
        created_at=row["created_at"],
        status=row["status"],
        age_confirmed_at=row["age_confirmed_at"],
        terms_version=row["terms_version"],
        rating_pref=row["rating_pref"],
        display_name=row["display_name"],
        source=row["source"],
        notes_opt_in=bool(row["notes_opt_in"]),
        stories_finished=int(row["stories_finished"]),
    )


def _table(row: sqlite3.Row) -> TableRef:
    return TableRef(
        id=row["id"],
        platform=row["platform"],
        external_id=row["external_id"],
        kind=row["kind"],
        host_player_id=row["host_player_id"],
        created_at=row["created_at"],
    )


class Identities:
    def __init__(self, db: MainDB, clock: Clock | None = None) -> None:
        self.db = db
        self.clock = clock or SystemClock()

    # -- players -----------------------------------------------------------------

    def find_player(self, platform: str, external_id: str | int) -> Player | None:
        row = self.db.query_one(
            "SELECT p.* FROM identities i JOIN players p ON p.id = i.player_id "
            "WHERE i.platform = ? AND i.external_id = ?",
            (platform, str(external_id)),
        )
        return _player(row) if row else None

    def player_for(
        self,
        platform: str,
        external_id: str | int,
        *,
        display_name: str | None = None,
        source: str | None = None,
    ) -> Player:
        """Return the player behind a platform id, creating one on first contact."""
        ext = str(external_id)
        name = clean_display_name(display_name)
        closed_reason = self.closed_reason(platform, ext)
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT player_id FROM identities WHERE platform = ? AND external_id = ?",
                (platform, ext),
            ).fetchone()
            if row:
                player_id = row[0]
                if name:
                    conn.execute(
                        "UPDATE players SET display_name = ? WHERE id = ? "
                        "AND (display_name IS NULL OR display_name != ?)",
                        (name, player_id, name),
                    )
            else:
                player_id = new_id(PLAYER)
                now = self.clock.now()
                # Someone whose account was closed and deleted does not get a fresh start.
                closed = closed_reason is not None
                conn.execute(
                    "INSERT INTO players (id, created_at, display_name, source, status) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (player_id, now, name, (source or None), "restricted" if closed else "active"),
                )
                if closed:
                    conn.execute(
                        "INSERT INTO player_flags (player_id, flag, value) VALUES (?, ?, ?)",
                        (player_id, "restricted_for", closed_reason),
                    )
                conn.execute(
                    "INSERT INTO identities (platform, external_id, player_id, linked_at) "
                    "VALUES (?, ?, ?, ?)",
                    (platform, ext, player_id, now),
                )
        player = self.get_player(player_id)
        assert player is not None
        return player

    def get_player(self, player_id: str) -> Player | None:
        row = self.db.query_one("SELECT * FROM players WHERE id = ?", (player_id,))
        return _player(row) if row else None

    def confirm_age(self, player_id: str, terms_version: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE players SET age_confirmed_at = COALESCE(age_confirmed_at, ?), "
                "terms_version = ? WHERE id = ?",
                (self.clock.now(), terms_version, player_id),
            )

    def set_status(self, player_id: str, status: str) -> None:
        if status not in PLAYER_STATUSES:
            raise ValueError(f"unknown player status: {status}")
        with self.db.tx() as conn:
            conn.execute("UPDATE players SET status = ? WHERE id = ?", (status, player_id))

    def set_notes(self, player_id: str, wanted: bool) -> None:
        """Whether a player has asked for the maker's occasional notes."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE players SET notes_opt_in = ? WHERE id = ?",
                (1 if wanted else 0, player_id),
            )

    def wanting_notes(self) -> list[str]:
        """The players who asked for notes and can still play."""
        rows = self.db.query(
            "SELECT id FROM players WHERE notes_opt_in = 1 AND status = 'active' ORDER BY id"
        )
        return [str(r["id"]) for r in rows]

    def set_rating_pref(self, player_id: str, rating: str) -> None:
        with self.db.tx() as conn:
            conn.execute("UPDATE players SET rating_pref = ? WHERE id = ?", (rating, player_id))

    def attach(self, player_id: str, platform: str, external_id: str | int) -> bool:
        """Give a player who is already here one more name on a platform. False when that
        name is already somebody's."""
        require_id(player_id, PLAYER)
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO identities (platform, external_id, player_id, linked_at) "
                "VALUES (?, ?, ?, ?)",
                (platform, str(external_id), player_id, self.clock.now()),
            )
            return cur.rowcount == 1

    def identities_of(self, player_id: str) -> list[tuple[str, str]]:
        rows = self.db.query(
            "SELECT platform, external_id FROM identities WHERE player_id = ? "
            "ORDER BY platform, external_id",
            (player_id,),
        )
        return [(r["platform"], r["external_id"]) for r in rows]

    def forget_player(self, player_id: str) -> None:
        """Remove everything that ties this id to a person.

        Ledgers keep the bare id, which now points at nobody. Story data lives in table
        folders and is removed by the caller.
        """
        require_id(player_id, PLAYER)
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute("DELETE FROM identities WHERE player_id = ?", (player_id,))
            conn.execute("DELETE FROM player_flags WHERE player_id = ?", (player_id,))
            conn.execute("DELETE FROM push_addresses WHERE player_id = ?", (player_id,))
            conn.execute(
                "UPDATE grants SET revoked_at = COALESCE(revoked_at, ?) WHERE player_id = ?",
                (now, player_id),
            )
            conn.execute(
                "UPDATE players SET display_name = NULL, source = NULL, notes_opt_in = 0, "
                "status = 'blocked', deleted_at = ? WHERE id = ?",
                (now, player_id),
            )

    @staticmethod
    def _join_heroes(conn: sqlite3.Connection, from_id: str, into_id: str) -> list[str]:
        """A hero of their own goes with them. The account joined to keeps the one it has;
        failing that it takes the other's. The day's tries of both are counted together,
        and no row is left under the id that now names nobody. Returns the name of the
        face that is nobody's now, the face of the hero that was not kept: read here,
        as part of the same change, so that none is left lying."""
        # A face still being drawn for the id that is going will have nobody to go to: it
        # is not waited for under the other.
        conn.execute("UPDATE heroes SET face = '' WHERE face LIKE 'coming%' AND player_id = ?",
                     (from_id,))  # fmt: skip
        rows = {
            row["player_id"]: row
            for row in conn.execute(
                "SELECT player_id, hero, sentence, made_at, day, made_today, face FROM heroes "
                "WHERE player_id IN (?, ?)", (from_id, into_id),
            )
        }  # fmt: skip
        theirs, kept = rows.get(from_id), rows.get(into_id)
        if theirs is None:
            return []
        if kept is None:
            conn.execute("UPDATE heroes SET player_id = ? WHERE player_id = ?",
                         (into_id, from_id))  # fmt: skip
            return []
        day = max(kept["day"], theirs["day"])
        tries = sum(int(row["made_today"]) for row in (kept, theirs) if row["day"] == day)
        chosen, other = (kept, theirs) if kept["hero"] != "null" else (theirs, kept)
        conn.execute(
            "UPDATE heroes SET hero = ?, sentence = ?, made_at = ?, face = ?, day = ?, "
            "made_today = ? WHERE player_id = ?",
            (chosen["hero"], chosen["sentence"], chosen["made_at"], chosen["face"], day, tries,
             into_id),
        )  # fmt: skip
        conn.execute("DELETE FROM heroes WHERE player_id = ?", (from_id,))
        return [str(other["face"])]

    def merge(self, from_id: str, into_id: str) -> list[str]:
        """Fold one account into another: its sign-ins, its tables, what it bought, what
        it has earned and what it kept all become the other's. The emptied account is
        closed. The cost ledger and the event log keep the old id, which now names nobody.

        Stories are in table folders: the caller rewrites who sits in them. Returns the
        names of kept faces that are nobody's now, for the caller to take away.
        """
        require_id(from_id, PLAYER)
        require_id(into_id, PLAYER)
        if from_id == into_id:
            return []
        now = self.clock.now()
        moved = ("grants", "orders", "payments", "subscriptions", "credits", "allowance_use",
                 "desk_items", "stamps", "shares", "sessions", "push_addresses",
                 "walks")  # fmt: skip
        # Where both accounts may hold the same thing, the one being joined to keeps its own.
        either = ("player_flags", "board_voices", "jam_votes", "daily_plays", "invite_uses")
        with self.db.tx() as conn:
            conn.execute("UPDATE identities SET player_id = ? WHERE player_id = ?",
                         (into_id, from_id))  # fmt: skip
            conn.execute("UPDATE game_tables SET host_player_id = ? WHERE host_player_id = ?",
                         (into_id, from_id))  # fmt: skip
            for table in moved:
                conn.execute(f"UPDATE {table} SET player_id = ? WHERE player_id = ?",
                             (into_id, from_id))  # fmt: skip
            for table in either:
                conn.execute(f"UPDATE OR IGNORE {table} SET player_id = ? WHERE player_id = ?",
                             (into_id, from_id))  # fmt: skip
                conn.execute(f"DELETE FROM {table} WHERE player_id = ?", (from_id,))
            conn.execute("UPDATE OR IGNORE founders SET player_id = ? WHERE player_id = ?",
                         (into_id, from_id))  # fmt: skip
            left = self._join_heroes(conn, from_id, into_id)
            conn.execute("DELETE FROM founders WHERE player_id = ?", (from_id,))
            conn.execute("DELETE FROM waitlist WHERE player_id = ?", (from_id,))
            old = conn.execute("SELECT * FROM players WHERE id = ?", (from_id,)).fetchone()
            if old is not None:
                conn.execute(
                    "UPDATE players SET stories_finished = stories_finished + ?, "
                    "age_confirmed_at = COALESCE(age_confirmed_at, ?), "
                    "terms_version = COALESCE(terms_version, ?) WHERE id = ?",
                    (int(old["stories_finished"]), old["age_confirmed_at"], old["terms_version"],
                     into_id),
                )  # fmt: skip
            conn.execute(
                "UPDATE players SET display_name = NULL, source = NULL, notes_opt_in = 0, "
                "status = 'blocked', deleted_at = ? WHERE id = ?",
                (now, from_id),
            )
        return left

    def private_tables_of(self, player_id: str) -> list[str]:
        """The tables that are this player's alone: their private chat, their app."""
        rows = self.db.query(
            "SELECT id FROM game_tables WHERE host_player_id = ? AND kind != 'group'", (player_id,)
        )
        return [str(row["id"]) for row in rows]

    def drop_table(self, table_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute("DELETE FROM game_tables WHERE id = ?", (table_id,))
            # What was drawn or spoken for that table goes with it.
            conn.execute("DELETE FROM media WHERE table_id = ?", (table_id,))

    def set_host(self, table_id: str, player_id: str | None) -> None:
        """Say who hosts a table. At a group table the host is whoever opened its story."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE game_tables SET host_player_id = ? WHERE id = ?", (player_id, table_id)
            )

    def group_tables(self) -> list[TableRef]:
        rows = self.db.query("SELECT * FROM game_tables WHERE kind = 'group' ORDER BY created_at")
        return [_table(row) for row in rows]

    # -- accounts that were closed, and must stay closed ---------------------------

    def _marker(self, platform: str, external_id: str) -> str:
        """A keyed hash of a platform id. The id itself is not kept anywhere."""
        key = self.db.kv_get("marker_key")
        if key is None:
            key = secrets.token_hex(32)
            self.db.kv_set("marker_key", key)
        message = f"{platform}:{external_id}".encode()
        return hmac.new(bytes.fromhex(key), message, hashlib.sha256).hexdigest()

    def remember_closed(self, player_id: str, reason: str) -> None:
        """Before a closed account is deleted, keep a marker so that it stays closed."""
        now = self.clock.now()
        with self.db.tx() as conn:
            for platform, external_id in self.identities_of(player_id):
                conn.execute(
                    "INSERT OR REPLACE INTO closed_identities (marker, reason, closed_at) "
                    "VALUES (?, ?, ?)",
                    (self._marker(platform, external_id), reason, now),
                )

    def closed_reason(self, platform: str, external_id: str | int) -> str | None:
        value = self.db.scalar(
            "SELECT reason FROM closed_identities WHERE marker = ?",
            (self._marker(platform, str(external_id)),),
        )
        return None if value is None else str(value)

    # -- tables ------------------------------------------------------------------

    def find_table(self, platform: str, external_id: str | int) -> TableRef | None:
        row = self.db.query_one(
            "SELECT * FROM game_tables WHERE platform = ? AND external_id = ?",
            (platform, str(external_id)),
        )
        return _table(row) if row else None

    def table_for(
        self,
        platform: str,
        external_id: str | int,
        kind: str,
        *,
        host_player_id: str | None = None,
    ) -> TableRef:
        if kind not in TABLE_KINDS:
            raise ValueError(f"unknown table kind: {kind}")
        ext = str(external_id)
        with self.db.tx() as conn:
            row = conn.execute(
                "SELECT id FROM game_tables WHERE platform = ? AND external_id = ?",
                (platform, ext),
            ).fetchone()
            if row:
                table_id = row[0]
            else:
                table_id = new_id(TABLE)
                conn.execute(
                    "INSERT INTO game_tables (id, platform, external_id, kind, "
                    "host_player_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (table_id, platform, ext, kind, host_player_id, self.clock.now()),
                )
        table = self.get_table(table_id)
        assert table is not None
        return table

    def get_table(self, table_id: str) -> TableRef | None:
        row = self.db.query_one("SELECT * FROM game_tables WHERE id = ?", (table_id,))
        return _table(row) if row else None

    def migrate_table(
        self, platform: str, old_external: str | int, new_external: str | int
    ) -> bool:
        """Follow a chat whose platform id changed (a group upgraded to a supergroup).

        The table keeps its internal id and its folder. Returns False when there was
        nothing to move or the new id is already taken by another table.
        """
        with self.db.tx() as conn:
            taken = conn.execute(
                "SELECT 1 FROM game_tables WHERE platform = ? AND external_id = ?",
                (platform, str(new_external)),
            ).fetchone()
            if taken:
                return False
            cur = conn.execute(
                "UPDATE game_tables SET external_id = ?, kind = 'group' "
                "WHERE platform = ? AND external_id = ?",
                (str(new_external), platform, str(old_external)),
            )
            moved = cur.rowcount > 0
            if moved:
                conn.execute(
                    "UPDATE allowlist SET external_id = ? WHERE platform = ? AND external_id = ? "
                    "AND NOT EXISTS (SELECT 1 FROM allowlist a2 WHERE a2.platform = ? "
                    "AND a2.external_id = ?)",
                    (str(new_external), platform, str(old_external), platform, str(new_external)),
                )
            return moved

    # -- allowlist ---------------------------------------------------------------

    def allow(self, platform: str, external_id: str | int, note: str | None = None) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO allowlist (platform, external_id, note, added_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(platform, external_id) DO UPDATE SET note = excluded.note",
                (platform, str(external_id), note, self.clock.now()),
            )

    def disallow(self, platform: str, external_id: str | int) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "DELETE FROM allowlist WHERE platform = ? AND external_id = ?",
                (platform, str(external_id)),
            )

    def is_allowed(self, platform: str, external_ids: Iterable[str | int]) -> bool:
        ids = [str(x) for x in external_ids if x is not None]
        if not ids:
            return False
        marks = ",".join("?" for _ in ids)
        row = self.db.query_one(
            f"SELECT 1 FROM allowlist WHERE platform = ? AND external_id IN ({marks}) LIMIT 1",
            (platform, *ids),
        )
        return row is not None

    def allowlist(self) -> list[tuple[str, str, str | None]]:
        rows = self.db.query(
            "SELECT platform, external_id, note FROM allowlist ORDER BY platform, added_at"
        )
        return [(r["platform"], r["external_id"], r["note"]) for r in rows]
