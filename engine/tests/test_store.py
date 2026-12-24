"""The store: identities, per-table isolation, path safety and the turn phases."""

from __future__ import annotations

import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from paracosm.clock import FakeClock
from paracosm.ids import CAMPAIGN, TABLE, TURN, is_id, new_id
from paracosm.store.db import MainDB
from paracosm.store.identities import Identities, clean_display_name
from paracosm.store.sqlite_util import Database
from paracosm.store.tables import TableStore, table_folder, tables_root

# -- ids and paths -------------------------------------------------------------------

BAD_TABLE_IDS = [
    "",
    "..",
    "../evil",
    "tb_../../../etc",
    "/etc/passwd",
    "tb_0123456789abcdeg",  # not hex
    "tb_0123456789abcde",  # too short
    "tb_0123456789abcdef0",  # too long
    "TB_0123456789abcdef",
    "pl_0123456789abcdef",  # right shape, wrong kind
    "tb_0123456789abcdef/..",
    "tb_0123456789abcdef\x00",
    "tb_0123456789abcdef\n",
]


def test_new_ids_are_well_formed_and_distinct() -> None:
    ids = {new_id(TABLE) for _ in range(500)}
    assert len(ids) == 500
    assert all(is_id(i, TABLE) for i in ids)


@pytest.mark.parametrize("bad", BAD_TABLE_IDS)
def test_only_a_table_id_can_name_a_folder(home: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        table_folder(home, bad)
    with pytest.raises(ValueError):
        TableStore(home, bad)


def test_table_folder_stays_under_the_tables_root(home: Path) -> None:
    tid = new_id(TABLE)
    folder = table_folder(home, tid)
    assert folder.parent == tables_root(home)
    assert folder.name == tid


def test_a_linked_table_folder_is_refused(home: Path, tmp_path: Path) -> None:
    tid = new_id(TABLE)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    tables_root(home).mkdir(parents=True)
    (tables_root(home) / tid).symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        TableStore(home, tid)


def test_a_folder_copied_under_another_id_is_refused(home: Path, clock: FakeClock) -> None:
    first, second = new_id(TABLE), new_id(TABLE)
    TableStore(home, first, clock).close()
    shutil.copytree(table_folder(home, first), table_folder(home, second))
    with pytest.raises(RuntimeError):
        TableStore(home, second, clock)


# -- isolation -------------------------------------------------------------------------


def _campaign(store: TableStore, marker: str) -> str:
    cid = new_id(CAMPAIGN)
    store.create_campaign(
        cid, world_id="w", form="short", rating="PG-13", rules_version=1, state={"marker": marker}
    )
    return cid


def test_two_tables_never_see_each_other(home: Path, clock: FakeClock) -> None:
    a, b = TableStore(home, new_id(TABLE), clock), TableStore(home, new_id(TABLE), clock)
    try:
        ca = _campaign(a, "CANARY-A")
        cb = _campaign(b, "CANARY-B")
        assert a.folder != b.folder
        assert a.campaign(cb) is None and b.campaign(ca) is None
        row_a, row_b = a.campaign(), b.campaign()
        assert row_a is not None and row_b is not None
        assert row_a.state == {"marker": "CANARY-A"}
        assert row_b.state == {"marker": "CANARY-B"}
        assert b"CANARY-A" not in (b.folder / "table.db").read_bytes()
        with pytest.raises(KeyError):
            a.set_active_campaign(cb)
    finally:
        a.close()
        b.close()


def test_clearing_the_active_campaign_deletes_nothing(home: Path, clock: FakeClock) -> None:
    with TableStore(home, new_id(TABLE), clock) as store:
        cid = _campaign(store, "kept")
        store.set_active_campaign(None)
        assert store.campaign() is None
        kept = store.campaign(cid)
        assert kept is not None and kept.state == {"marker": "kept"}


# -- turn phases -----------------------------------------------------------------------


def test_an_action_delivered_twice_is_one_turn(home: Path, clock: FakeClock) -> None:
    with TableStore(home, new_id(TABLE), clock) as store:
        cid = _campaign(store, "x")
        first, new1 = store.accept_turn(
            new_id(TURN), action_id="tg:1", player_id="pl_a", action={"n": 1}, campaign_id=cid
        )
        again, new2 = store.accept_turn(
            new_id(TURN), action_id="tg:1", player_id="pl_a", action={"n": 1}, campaign_id=cid
        )
        assert new1 and not new2
        assert again.id == first.id and again.seq == 1
        second, _ = store.accept_turn(
            new_id(TURN), action_id="tg:2", player_id="pl_a", action={"n": 2}, campaign_id=cid
        )
        assert second.seq == 2 and store.last_seq() == 2


def test_a_turn_moves_through_its_phases(home: Path, clock: FakeClock) -> None:
    with TableStore(home, new_id(TABLE), clock) as store:
        cid = _campaign(store, "start")
        turn, _ = store.accept_turn(
            new_id(TURN), action_id="tg:1", player_id="pl_a", action={}, campaign_id=cid
        )
        assert [t.id for t in store.open_turns()] == [turn.id]

        store.save_work(turn.id, {"check": "wits"}, rolls=[{"die": 14}], campaign_id=cid)
        rolled = store.turn(turn.id)
        assert rolled is not None and rolled.phase == "rolled" and rolled.work == {"check": "wits"}
        assert store.roll_log(cid) == [{"die": 14}]

        store.commit_turn(
            turn.id,
            reply={"text": "You open the door."},
            outbox=[{"kind": "event"}],
            campaign_id=cid,
            state={"marker": "after"},
            journal={"summary": "opened the door"},
        )
        committed = store.turn(turn.id)
        row = store.campaign(cid)
        assert committed is not None and committed.phase == "committed"
        assert committed.reply == {"text": "You open the door."}
        assert row is not None and row.state == {"marker": "after"}
        assert store.journal_tail(cid) == [{"summary": "opened the door"}]
        assert [t.id for t in store.open_turns()] == [turn.id]  # not yet delivered

        store.mark_outbox_done(turn.id)
        store.mark_delivered(turn.id)
        assert store.open_turns() == []
        with pytest.raises(RuntimeError):
            store.commit_turn(turn.id, reply={"text": "again"})


def test_a_failed_commit_changes_nothing(home: Path, clock: FakeClock) -> None:
    with TableStore(home, new_id(TABLE), clock) as store:
        cid = _campaign(store, "before")
        turn, _ = store.accept_turn(
            new_id(TURN), action_id="tg:1", player_id="pl_a", action={}, campaign_id=cid
        )
        with pytest.raises(TypeError):
            store.commit_turn(
                turn.id,
                reply={"text": "half"},
                campaign_id=cid,
                state={"marker": "after"},
                journal={"bad": object()},  # cannot be written, so the whole turn must not be
            )
        row, same = store.campaign(cid), store.turn(turn.id)
        assert row is not None and row.state == {"marker": "before"}
        assert same is not None and same.phase == "accepted" and same.reply is None
        assert store.journal_tail(cid) == []


def test_journal_and_rolls_are_append_only(home: Path, clock: FakeClock) -> None:
    with TableStore(home, new_id(TABLE), clock) as store:
        cid = _campaign(store, "x")
        turn, _ = store.accept_turn(
            new_id(TURN), action_id="tg:1", player_id="pl_a", action={}, campaign_id=cid
        )
        store.save_work(turn.id, {}, rolls=[{"die": 3}], campaign_id=cid)
        store.commit_turn(turn.id, reply={"text": "t"}, campaign_id=cid, journal={"s": 1})
        for table in ("journal", "rolls"):
            with pytest.raises(sqlite3.DatabaseError):
                store.db.execute(f"UPDATE {table} SET ts = 0")
            with pytest.raises(sqlite3.DatabaseError):
                store.db.execute(f"DELETE FROM {table}")


# -- identities ------------------------------------------------------------------------


def test_one_platform_id_is_one_player(db: MainDB, clock: FakeClock) -> None:
    ids = Identities(db, clock)
    first = ids.player_for("telegram", 111, display_name="Ada")
    again = ids.player_for("telegram", "111")
    other = ids.player_for("telegram", 222)
    assert first.id == again.id != other.id
    assert again.display_name == "Ada"
    assert ids.find_player("telegram", 333) is None


def test_first_contact_from_many_threads_makes_one_player(db: MainDB, clock: FakeClock) -> None:
    ids = Identities(db, clock)
    seen: list[str] = []
    barrier = threading.Barrier(8)

    def arrive() -> None:
        barrier.wait()
        seen.append(ids.player_for("telegram", 999).id)

    threads = [threading.Thread(target=arrive) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(set(seen)) == 1
    assert db.scalar("SELECT COUNT(*) FROM players") == 1


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  Ada   Lovelace ", "Ada Lovelace"),
        ("Bob‮​\x00\x1b[31m", "Bob[31m"),
        ("line\nbreak\ttab", "line break tab"),
        ("x" * 200, "x" * 40),
        ("​‍", None),
        (None, None),
    ],
)
def test_display_names_are_cleaned(raw: str | None, clean: str | None) -> None:
    assert clean_display_name(raw) == clean


def test_a_group_keeps_its_table_when_its_id_changes(db: MainDB, clock: FakeClock) -> None:
    ids = Identities(db, clock)
    table = ids.table_for("telegram", -1001, "group")
    ids.allow("telegram", -1001)
    assert ids.migrate_table("telegram", -1001, -1009990001)
    moved = ids.find_table("telegram", -1009990001)
    assert moved is not None and moved.id == table.id
    assert ids.find_table("telegram", -1001) is None
    assert ids.is_allowed("telegram", [-1009990001])
    assert not ids.migrate_table("telegram", -1001, -1009990002)  # nothing left to move


def test_forgetting_a_player_keeps_the_ledger_and_drops_the_person(
    db: MainDB, clock: FakeClock
) -> None:
    from paracosm.llm.costs import Ledger

    ids = Identities(db, clock)
    player = ids.player_for("telegram", 111, display_name="Ada", source="x-post")
    Ledger(db, {}, clock).record(budget="free_play", kind="llm", cost_usd=0.01, player_id=player.id)
    ids.forget_player(player.id)
    assert ids.find_player("telegram", 111) is None
    gone = ids.get_player(player.id)
    assert gone is not None and gone.display_name is None and gone.status == "blocked"
    assert db.scalar("SELECT COUNT(*) FROM usage_ledger WHERE player_id = ?", (player.id,)) == 1
    # The same person arriving again is a stranger with a new id.
    assert ids.player_for("telegram", 111).id != player.id


# -- a database's shape is changed once, whoever opens it ------------------------------------------

CHANGES = [
    (1, "CREATE TABLE notes (key TEXT PRIMARY KEY, value TEXT);"),
    (2, "ALTER TABLE notes ADD COLUMN at REAL;"),
    (3, "INSERT INTO notes (key, value) VALUES ('made', 'once');"),
]


def _made(db: Database) -> tuple[list[int], int]:
    versions = [int(row[0]) for row in db.query("SELECT version FROM schema_version ORDER BY 1")]
    return versions, int(db.scalar("SELECT COUNT(*) FROM notes"))


def test_several_that_open_a_new_database_at_once_all_find_it_made_once(tmp_path: Path) -> None:
    """The app's first screen asks several things at once, and each opens the player's
    table for the first time. Each used to set out to make the same first change, and all
    but one failed with "table already exists" or "database is locked": an error where
    the shelf should be."""

    def open_it(path: Path, gate: threading.Barrier, opened: list[Any]) -> None:
        gate.wait()
        try:
            opened.append(Database(path, CHANGES))
        except Exception as exc:  # what it used to do
            opened.append(repr(exc))

    for round_ in range(40):
        gate, opened = threading.Barrier(6), []
        threads = [
            threading.Thread(target=open_it, args=(tmp_path / f"{round_}.db", gate, opened))
            for _ in range(6)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        assert [db for db in opened if isinstance(db, str)] == [] and len(opened) == 6
        assert _made(opened[0]) == ([1, 2, 3], 1)  # each change once, the one that adds a row too
        for db in opened:
            db.close()


def test_a_change_made_elsewhere_is_left_alone_and_one_that_fails_says_so(tmp_path: Path) -> None:
    db = Database(tmp_path / "one.db", CHANGES)
    # Another opener, which read the file before these changes were written, tries each
    # again: none is made twice, not even the one that would not fail if it were.
    for version, script in CHANGES:
        db._change(db.conn(), version, script)
    assert _made(db) == ([1, 2, 3], 1)
    # A change that cannot be made says so, is not written down, and leaves nothing open.
    with pytest.raises(sqlite3.OperationalError):
        db._change(db.conn(), 4, "CREATE TABLE notes (key TEXT);")
    assert _made(db) == ([1, 2, 3], 1) and not db.conn().in_transaction
    # Nor is a change whose own rows break a rule mistaken for one made elsewhere.
    with pytest.raises(sqlite3.IntegrityError):
        db._change(db.conn(), 4, "INSERT INTO notes (key, value) VALUES ('made', 'twice');")
    assert _made(db) == ([1, 2, 3], 1) and not db.conn().in_transaction
    db.close()
    # A file from before this rule was written opens as it is, and gains the rule.
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript(
        "CREATE TABLE schema_version (version INTEGER NOT NULL);"
        "INSERT INTO schema_version VALUES (1); INSERT INTO schema_version VALUES (2);"
        "CREATE TABLE notes (key TEXT PRIMARY KEY, value TEXT, at REAL);"
    )
    old.close()
    older = Database(tmp_path / "old.db", CHANGES)
    assert _made(older) == ([1, 2, 3], 1)
    with pytest.raises(sqlite3.IntegrityError):
        older.execute("INSERT INTO schema_version (version) VALUES (3)")
    older.close()


def test_a_file_in_which_a_change_was_once_written_down_twice_still_opens(tmp_path: Path) -> None:
    """Before each change had a number that could be written once, two openers at the same
    moment could both write it. Such a file must open after the update as it did before:
    one of each number is kept, its rows are as they were, and the changes go on from there."""
    old = sqlite3.connect(tmp_path / "twice.db")
    old.executescript(
        "CREATE TABLE schema_version (version INTEGER NOT NULL);"
        "INSERT INTO schema_version VALUES (1); INSERT INTO schema_version VALUES (2);"
        "INSERT INTO schema_version VALUES (2); INSERT INTO schema_version VALUES (1);"
        "CREATE TABLE notes (key TEXT PRIMARY KEY, value TEXT, at REAL);"
        "INSERT INTO notes (key, value) VALUES ('theirs', 'kept');"
    )
    old.close()
    db = Database(tmp_path / "twice.db", CHANGES)
    assert _made(db) == ([1, 2, 3], 2)
    assert db.scalar("SELECT value FROM notes WHERE key = 'theirs'") == "kept"
    # And the rule holds from this opening on, not from the next.
    assert db.scalar("SELECT 1 FROM sqlite_master WHERE name = 'schema_version_once'") == 1
    db.close()
    again = Database(tmp_path / "twice.db", CHANGES)  # and opens again, as any file does
    assert _made(again) == ([1, 2, 3], 2)
    again.close()
