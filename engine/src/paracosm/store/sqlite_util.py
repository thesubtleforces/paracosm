"""A small, thread-safe wrapper over sqlite3 shared by both stores."""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

Params = Sequence[Any] | dict[str, Any]

_OPENING = threading.Lock()  # see Database.__init__


class Database:
    """One SQLite file, one connection per thread, explicit write transactions.

    Durability is set to FULL: a committed turn must survive a power cut, or a replayed
    update could roll different dice for a turn the player already saw.
    """

    def __init__(self, path: Path, migrations: Sequence[tuple[int, str]]) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._all_lock = threading.Lock()
        self._closed = False
        # One file is made ready at a time. Two threads that open the same new file in
        # one moment would both set about turning its journal over and making its first
        # change, and SQLite answers one of them "database is locked".
        with _OPENING:
            self._migrate(migrations)

    def conn(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("database is closed")
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=10.0, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
            self._local.conn = conn
            with self._all_lock:
                self._all.append(conn)
        return conn

    def close(self) -> None:
        self._closed = True
        with self._all_lock:
            conns, self._all = self._all, []
        for conn in conns:
            # A connection owned by another thread cannot be closed from here;
            # it is released when that thread ends.
            with contextlib.suppress(sqlite3.ProgrammingError):
                conn.close()
        self._local = threading.local()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """A write transaction. Nested use joins the outer transaction."""
        conn = self.conn()
        if conn.in_transaction:
            yield conn
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    def execute(self, sql: str, params: Params = ()) -> sqlite3.Cursor:
        return self.conn().execute(sql, params)

    def query(self, sql: str, params: Params = ()) -> list[sqlite3.Row]:
        return list(self.conn().execute(sql, params).fetchall())

    def query_one(self, sql: str, params: Params = ()) -> sqlite3.Row | None:
        row = self.conn().execute(sql, params).fetchone()
        return row if row is not None else None

    def scalar(self, sql: str, params: Params = ()) -> Any:
        row = self.conn().execute(sql, params).fetchone()
        return None if row is None else row[0]

    def _migrate(self, migrations: Sequence[tuple[int, str]]) -> None:
        conn = self.conn()
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        # Each change is made once, whoever opens the file. Two that open a new file in
        # the same moment both set out to make its first change: the second finds it
        # written down, and leaves it alone.
        once = "CREATE UNIQUE INDEX IF NOT EXISTS schema_version_once ON schema_version (version)"
        try:
            conn.execute(once)
        except sqlite3.IntegrityError:
            # A file from before this rule, in which two openers once wrote the same
            # number down. One of each is kept, and the file opens as it always did.
            with self.tx() as tx:
                tx.execute(
                    "DELETE FROM schema_version WHERE rowid NOT IN "
                    "(SELECT MIN(rowid) FROM schema_version GROUP BY version)"
                )
                tx.execute(once)
        current = self.schema_version()
        for version, script in sorted(migrations):
            if version > current:
                self._change(conn, version, script)

    def _change(self, conn: sqlite3.Connection, version: int, script: str) -> None:
        """Make one change to the file's shape, unless another opener has made it."""
        try:
            # executescript commits any open transaction first, so the change is wrapped in
            # its own explicit transaction inside the script. Its number is written first:
            # where it is there already, nothing of the change is tried.
            conn.executescript(
                f"BEGIN IMMEDIATE;\n"
                f"INSERT INTO schema_version (version) VALUES ({int(version)});\n"
                f"{script}\nCOMMIT;"
            )
        except BaseException as failed:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            made_elsewhere = isinstance(failed, sqlite3.IntegrityError)
            if not (made_elsewhere and self.schema_version() >= version):
                raise

    def schema_version(self) -> int:
        return int(self.scalar("SELECT MAX(version) FROM schema_version") or 0)


def append_only(table: str) -> str:
    """SQL for triggers that make a table append-only."""
    return (
        f"CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table} "
        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;\n"
        f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;\n"
    )
