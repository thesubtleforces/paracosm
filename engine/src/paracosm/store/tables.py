"""One folder per table, holding that table's own database.

A worker handling a table opens only this folder. There is no shared registry of active
games to clobber and no query that can reach across tables, which is what July's
cross-campaign bleed came down to.

A turn moves through four phases, each written down before the next begins:

    accepted  -> the action is recorded (and de-duplicated by its id)
    rolled    -> the checks and the dice are recorded, before anyone sees them
    committed -> the new state and the finished reply are saved, in one transaction
    delivered -> the reply reached the player and the side effects were applied

After a crash, any turn short of "delivered" is picked up where it stopped.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paracosm.clock import Clock, SystemClock
from paracosm.ids import TABLE, require_id
from paracosm.store.sqlite_util import Database, append_only

PHASES = ("accepted", "rolled", "committed", "delivered")
KEPT_DIR = "kept"  # pictures kept beside the stories they belong to (store/mediastore.py)

_V1 = f"""
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE campaigns (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    ended_at REAL,
    status TEXT NOT NULL DEFAULT 'active',          -- active | ended | shelved
    world_id TEXT,
    form TEXT NOT NULL,                             -- short | full | feature | epic | infinite
    rating TEXT NOT NULL,
    rules_version INTEGER NOT NULL,
    state TEXT NOT NULL,
    spine TEXT
);

CREATE TABLE turns (
    id TEXT PRIMARY KEY,
    seq INTEGER NOT NULL UNIQUE,
    campaign_id TEXT,
    action_id TEXT NOT NULL UNIQUE,
    player_id TEXT NOT NULL,
    phase TEXT NOT NULL,
    action TEXT NOT NULL,
    work TEXT,                                      -- checks, dice and notes for a resume
    reply TEXT,
    outbox TEXT,
    outbox_done INTEGER NOT NULL DEFAULT 0,
    delivery TEXT,
    created_at REAL NOT NULL,
    committed_at REAL,
    delivered_at REAL
);
CREATE INDEX turns_open ON turns(phase) WHERE phase != 'delivered';

CREATE TABLE journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    turn_id TEXT,
    ts REAL NOT NULL,
    entry TEXT NOT NULL
);
CREATE INDEX journal_campaign ON journal(campaign_id, id);
{append_only("journal")}

CREATE TABLE rolls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    ts REAL NOT NULL,
    record TEXT NOT NULL
);
CREATE INDEX rolls_campaign ON rolls(campaign_id, id);
{append_only("rolls")}
"""

# Version 2: one story can be taken off a table's shelf without deleting the table. The
# journal and the roll log stay append-only for every story that is not being deleted.
_V2 = """
DROP TRIGGER journal_no_delete;
CREATE TRIGGER journal_no_delete BEFORE DELETE ON journal
WHEN NOT EXISTS (SELECT 1 FROM campaigns c WHERE c.id = OLD.campaign_id AND c.status = 'deleted')
BEGIN SELECT RAISE(ABORT, 'journal is append-only'); END;
DROP TRIGGER rolls_no_delete;
CREATE TRIGGER rolls_no_delete BEFORE DELETE ON rolls
WHEN NOT EXISTS (SELECT 1 FROM campaigns c WHERE c.id = OLD.campaign_id AND c.status = 'deleted')
BEGIN SELECT RAISE(ABORT, 'rolls is append-only'); END;
"""

TABLE_MIGRATIONS: list[tuple[int, str]] = [(1, _V1), (2, _V2)]


@dataclass(frozen=True)
class CampaignRow:
    id: str
    created_at: float
    updated_at: float
    ended_at: float | None
    status: str
    world_id: str | None
    form: str
    rating: str
    rules_version: int
    state: dict[str, Any]
    spine: dict[str, Any] | None


@dataclass(frozen=True)
class TurnRow:
    id: str
    seq: int
    campaign_id: str | None
    action_id: str
    player_id: str
    phase: str
    action: dict[str, Any]
    work: dict[str, Any]
    reply: dict[str, Any] | None
    outbox: list[dict[str, Any]]
    outbox_done: bool
    delivery: dict[str, Any]
    created_at: float
    committed_at: float | None
    delivered_at: float | None


def _loads(text: str | None, default: Any) -> Any:
    return default if text is None else json.loads(text)


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _campaign(row: sqlite3.Row) -> CampaignRow:
    return CampaignRow(
        id=row["id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        ended_at=row["ended_at"],
        status=row["status"],
        world_id=row["world_id"],
        form=row["form"],
        rating=row["rating"],
        rules_version=int(row["rules_version"]),
        state=_loads(row["state"], {}),
        spine=_loads(row["spine"], None),
    )


def _turn(row: sqlite3.Row) -> TurnRow:
    return TurnRow(
        id=row["id"],
        seq=int(row["seq"]),
        campaign_id=row["campaign_id"],
        action_id=row["action_id"],
        player_id=row["player_id"],
        phase=row["phase"],
        action=_loads(row["action"], {}),
        work=_loads(row["work"], {}),
        reply=_loads(row["reply"], None),
        outbox=_loads(row["outbox"], []),
        outbox_done=bool(row["outbox_done"]),
        delivery=_loads(row["delivery"], {}),
        created_at=row["created_at"],
        committed_at=row["committed_at"],
        delivered_at=row["delivered_at"],
    )


def tables_root(home: Path) -> Path:
    return (Path(home) / "tables").resolve()


def table_folder(home: Path, table_id: str) -> Path:
    """The folder for a table. Only a well-formed table id can name one."""
    tid = require_id(table_id, TABLE)
    root = tables_root(home)
    folder = root / tid
    if folder.parent != root:
        raise ValueError("table folder escapes the tables root")
    if folder.is_symlink():
        raise ValueError("table folder must not be a link")
    return folder


class TableStore:
    """Everything one table has ever played. Bound to a single table id for life."""

    def __init__(self, home: Path, table_id: str, clock: Clock | None = None) -> None:
        self.table_id = require_id(table_id, TABLE)
        self.folder = table_folder(home, table_id)
        self.clock = clock or SystemClock()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.folder / "table.db", TABLE_MIGRATIONS)
        owner = self.meta_get("table_id")
        if owner is None:
            self.meta_set("table_id", self.table_id)
        elif owner != self.table_id:
            raise RuntimeError("table folder belongs to a different table")

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> TableStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @staticmethod
    def exists(home: Path, table_id: str) -> bool:
        return (table_folder(home, table_id) / "table.db").exists()

    @staticmethod
    def destroy(home: Path, table_id: str) -> None:
        """Delete a table's folder. Callers decide who may ask for this."""
        folder = table_folder(home, table_id)
        if folder.exists():
            shutil.rmtree(folder)

    # -- meta ----------------------------------------------------------------------

    def meta_get(self, key: str, default: str | None = None) -> str | None:
        value = self.db.scalar("SELECT value FROM meta WHERE key = ?", (key,))
        return default if value is None else str(value)

    def meta_set(self, key: str, value: str | None) -> None:
        with self.db.tx() as conn:
            if value is None:
                conn.execute("DELETE FROM meta WHERE key = ?", (key,))
            else:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, value),
                )

    # -- campaigns -----------------------------------------------------------------

    def create_campaign(
        self,
        campaign_id: str,
        *,
        world_id: str | None,
        form: str,
        rating: str,
        rules_version: int,
        state: dict[str, Any],
        spine: dict[str, Any] | None = None,
        make_active: bool = True,
    ) -> CampaignRow:
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO campaigns (id, created_at, updated_at, world_id, form, rating, "
                "rules_version, state, spine) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    campaign_id,
                    now,
                    now,
                    world_id,
                    form,
                    rating,
                    rules_version,
                    _dumps(state),
                    None if spine is None else _dumps(spine),
                ),
            )
            if make_active:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('active_campaign', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (campaign_id,),
                )
        row = self.campaign(campaign_id)
        assert row is not None
        return row

    def active_campaign_id(self) -> str | None:
        return self.meta_get("active_campaign")

    def set_active_campaign(self, campaign_id: str | None) -> None:
        """Point the table at a campaign, or at none. Never deletes anything."""
        if campaign_id is not None and self.campaign(campaign_id) is None:
            raise KeyError("no such campaign at this table")
        self.meta_set("active_campaign", campaign_id)

    def campaign(self, campaign_id: str | None = None) -> CampaignRow | None:
        cid = campaign_id or self.active_campaign_id()
        if cid is None:
            return None
        row = self.db.query_one("SELECT * FROM campaigns WHERE id = ?", (cid,))
        return _campaign(row) if row else None

    def campaigns(self) -> list[CampaignRow]:
        return [_campaign(r) for r in self.db.query("SELECT * FROM campaigns ORDER BY created_at")]

    def copy_campaign(self, source_id: str, new_id: str, state: dict[str, Any]) -> None:
        """A second copy of a story as it stands, with its whole journal and roll log, and
        the notes kept beside it. The original is not touched."""
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO campaigns (id, created_at, updated_at, status, world_id, form, "
                "rating, rules_version, state, spine) SELECT ?, ?, ?, 'active', world_id, form, "
                "rating, rules_version, ?, spine FROM campaigns WHERE id = ?",
                (new_id, now, now, _dumps(state), source_id),
            )
            conn.execute(
                "INSERT INTO journal (campaign_id, turn_id, ts, entry) "
                "SELECT ?, turn_id, ts, entry FROM journal WHERE campaign_id = ? ORDER BY id",
                (new_id, source_id),
            )
            conn.execute(
                "INSERT INTO rolls (campaign_id, turn_id, ts, record) "
                "SELECT ?, turn_id, ts, record FROM rolls WHERE campaign_id = ? ORDER BY id",
                (new_id, source_id),
            )
            notes = conn.execute(
                "SELECT key, value FROM meta WHERE instr(key, ?) > 0", (source_id,)
            ).fetchall()
            for note in notes:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(note["key"]).replace(source_id, new_id), note["value"]),
                )

    def delete_campaign(self, campaign_id: str) -> None:
        """Take one story off the shelf for good: its state, its plan, its journal, its
        rolls, the notes kept beside it, and what was said in its turns. The turns' own
        rows stay, emptied, so that an old button or a repeated message is still known."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE campaigns SET status = 'deleted', state = '{}', spine = NULL, "
                "updated_at = ? WHERE id = ?",
                (self.clock.now(), campaign_id),
            )
            conn.execute("DELETE FROM journal WHERE campaign_id = ?", (campaign_id,))
            conn.execute("DELETE FROM rolls WHERE campaign_id = ?", (campaign_id,))
            conn.execute(
                "UPDATE turns SET action = '{}', work = NULL, reply = NULL, outbox = NULL, "
                "delivery = NULL WHERE campaign_id = ? AND phase = 'delivered' "
                "AND outbox_done = 1",
                (campaign_id,),
            )
            conn.execute("DELETE FROM meta WHERE instr(key, ?) > 0", (campaign_id,))
            conn.execute(
                "DELETE FROM meta WHERE key = 'active_campaign' AND value = ?", (campaign_id,)
            )
        # And the pictures kept for it: its opening, its ending, its chronicle.
        kept = self.folder / KEPT_DIR / campaign_id
        if kept.parent == self.folder / KEPT_DIR and kept.is_dir() and not kept.is_symlink():
            shutil.rmtree(kept)

    def save_spine(self, campaign_id: str, spine: dict[str, Any]) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE campaigns SET spine = ?, updated_at = ? WHERE id = ?",
                (_dumps(spine), self.clock.now(), campaign_id),
            )

    def save_state(self, campaign_id: str, state: dict[str, Any]) -> None:
        """Write state outside a turn (setup, migrations). Turns use commit_turn."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE campaigns SET state = ?, updated_at = ? WHERE id = ?",
                (_dumps(state), self.clock.now(), campaign_id),
            )

    # -- turns ---------------------------------------------------------------------

    def last_seq(self) -> int:
        return int(self.db.scalar("SELECT COALESCE(MAX(seq), 0) FROM turns") or 0)

    def turn(self, turn_id: str) -> TurnRow | None:
        row = self.db.query_one("SELECT * FROM turns WHERE id = ?", (turn_id,))
        return _turn(row) if row else None

    def turn_by_seq(self, seq: int) -> TurnRow | None:
        row = self.db.query_one("SELECT * FROM turns WHERE seq = ?", (seq,))
        return _turn(row) if row else None

    def turn_by_action(self, action_id: str) -> TurnRow | None:
        row = self.db.query_one("SELECT * FROM turns WHERE action_id = ?", (action_id,))
        return _turn(row) if row else None

    def accept_turn(
        self,
        turn_id: str,
        *,
        action_id: str,
        player_id: str,
        action: dict[str, Any],
        campaign_id: str | None,
    ) -> tuple[TurnRow, bool]:
        """Record an action. Returns the turn and whether it is new.

        The same action id always maps to the same turn, so an update delivered twice
        produces one turn.
        """
        with self.db.tx() as conn:
            existing = conn.execute(
                "SELECT * FROM turns WHERE action_id = ?", (action_id,)
            ).fetchone()
            if existing:
                return _turn(existing), False
            seq = int(conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM turns").fetchone()[0])
            conn.execute(
                "INSERT INTO turns (id, seq, campaign_id, action_id, player_id, phase, action, "
                "created_at) VALUES (?, ?, ?, ?, ?, 'accepted', ?, ?)",
                (turn_id, seq, campaign_id, action_id, player_id, _dumps(action), self.clock.now()),
            )
        row = self.turn(turn_id)
        assert row is not None
        return row, True

    def save_work(
        self,
        turn_id: str,
        work: dict[str, Any],
        *,
        rolls: list[dict[str, Any]] | None = None,
        campaign_id: str | None = None,
    ) -> None:
        """Record the checks and dice for a turn before anything is shown."""
        now = self.clock.now()
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE turns SET work = ?, phase = 'rolled' WHERE id = ? AND phase = 'accepted'",
                (_dumps(work), turn_id),
            )
            for record in rolls or []:
                if campaign_id is None:
                    raise ValueError("rolls need a campaign")
                conn.execute(
                    "INSERT INTO rolls (campaign_id, turn_id, ts, record) VALUES (?, ?, ?, ?)",
                    (campaign_id, turn_id, now, _dumps(record)),
                )

    def set_delivery(self, turn_id: str, delivery: dict[str, Any]) -> None:
        """Remember where the reply is being delivered (for example a message id)."""
        with self.db.tx() as conn:
            conn.execute("UPDATE turns SET delivery = ? WHERE id = ?", (_dumps(delivery), turn_id))

    def commit_turn(
        self,
        turn_id: str,
        *,
        reply: dict[str, Any],
        outbox: list[dict[str, Any]] | None = None,
        campaign_id: str | None = None,
        state: dict[str, Any] | None = None,
        journal: dict[str, Any] | None = None,
        campaign_status: str | None = None,
    ) -> None:
        """Save the new state and the finished reply together, or not at all."""
        now = self.clock.now()
        with self.db.tx() as conn:
            cur = conn.execute(
                "UPDATE turns SET phase = 'committed', reply = ?, outbox = ?, committed_at = ?, "
                "campaign_id = COALESCE(?, campaign_id) "
                "WHERE id = ? AND phase IN ('accepted', 'rolled')",
                (_dumps(reply), _dumps(outbox or []), now, campaign_id, turn_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("turn is not open for commit")
            if campaign_id is not None and state is not None:
                conn.execute(
                    "UPDATE campaigns SET state = ?, updated_at = ? WHERE id = ?",
                    (_dumps(state), now, campaign_id),
                )
            if campaign_id is not None and campaign_status is not None:
                ended = now if campaign_status == "ended" else None
                conn.execute(
                    "UPDATE campaigns SET status = ?, ended_at = COALESCE(?, ended_at) "
                    "WHERE id = ?",
                    (campaign_status, ended, campaign_id),
                )
            if campaign_id is not None and journal is not None:
                conn.execute(
                    "INSERT INTO journal (campaign_id, turn_id, ts, entry) VALUES (?, ?, ?, ?)",
                    (campaign_id, turn_id, now, _dumps(journal)),
                )

    def mark_outbox_done(self, turn_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute("UPDATE turns SET outbox_done = 1 WHERE id = ?", (turn_id,))

    def mark_delivered(self, turn_id: str) -> None:
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE turns SET phase = 'delivered', delivered_at = ? "
                "WHERE id = ? AND phase = 'committed'",
                (self.clock.now(), turn_id),
            )

    def overtaken(self, seq: int) -> bool:
        """Whether a later turn at this table has already been played out. A turn that
        failed, and comes back after the table has moved on, is no longer the next thing
        that happened here."""
        row = self.db.query_one(
            "SELECT 1 FROM turns WHERE seq > ? AND phase IN ('committed', 'delivered') LIMIT 1",
            (seq,),
        )
        return row is not None

    def move_to_end(self, turn_id: str) -> TurnRow:
        """Give a turn that has not been played at all the next place in the table's
        order. Its old place is left empty.

        A place is taken when a turn is accepted, and a turn that fails can be played
        long after, when later turns have been. Whoever reads a table in order, from the
        last place they have (the app does), would never be shown it in its old place.
        What is said now is said after everything already said.

        Only a turn that is still as it was accepted: once dice are cast for a turn, its
        place is written down beside them, and it stays where it is."""
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE turns SET seq = (SELECT MAX(seq) + 1 FROM turns) "
                "WHERE id = ? AND phase = 'accepted'",
                (turn_id,),
            )
        row = self.turn(turn_id)
        assert row is not None
        return row

    def open_turns(self) -> list[TurnRow]:
        """Turns that have not finished delivery, oldest first."""
        rows = self.db.query(
            "SELECT * FROM turns WHERE phase != 'delivered' OR outbox_done = 0 ORDER BY seq"
        )
        return [_turn(r) for r in rows]

    def turns_after(self, seq: int, limit: int = 50) -> list[TurnRow]:
        """The turns that have a reply, after a given one, oldest first: a table's feed."""
        rows = self.db.query(
            "SELECT * FROM turns WHERE seq > ? AND phase IN ('committed', 'delivered') "
            "AND reply IS NOT NULL ORDER BY seq LIMIT ?",
            (int(seq), int(limit)),
        )
        return [_turn(r) for r in rows]

    def latest_turn(self, campaign_id: str | None = None) -> TurnRow | None:
        if campaign_id is None:
            row = self.db.query_one("SELECT * FROM turns ORDER BY seq DESC LIMIT 1")
        else:
            row = self.db.query_one(
                "SELECT * FROM turns WHERE campaign_id = ? AND phase IN ('committed','delivered') "
                "ORDER BY seq DESC LIMIT 1",
                (campaign_id,),
            )
        return _turn(row) if row else None

    # -- journal and rolls -----------------------------------------------------------

    def journal_tail(self, campaign_id: str, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT entry FROM journal WHERE campaign_id = ? ORDER BY id DESC LIMIT ?",
            (campaign_id, limit),
        )
        return [json.loads(r["entry"]) for r in reversed(rows)]

    def journal_count(self, campaign_id: str) -> int:
        return int(
            self.db.scalar("SELECT COUNT(*) FROM journal WHERE campaign_id = ?", (campaign_id,))
            or 0
        )

    def roll_log(self, campaign_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        sql = "SELECT record FROM rolls WHERE campaign_id = ? ORDER BY id"
        params: tuple[Any, ...] = (campaign_id,)
        if limit is not None:
            sql = (
                "SELECT record FROM (SELECT id, record FROM rolls WHERE campaign_id = ? "
                "ORDER BY id DESC LIMIT ?) ORDER BY id"
            )
            params = (campaign_id, limit)
        return [json.loads(r["record"]) for r in self.db.query(sql, params)]
