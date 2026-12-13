"""Notifications on a player's phone.

The app can be told three things while nobody is looking at it, and nothing else:

- a story has been left waiting (only for a player who asked to be reminded);
- the maker has answered a note;
- a chronicle that was asked for is ready.

Each is one of the game's own fixed lines. A notification shows on a locked screen, to
whoever picks the phone up, so nothing of a story is ever in one: not its title, not a
name, not a word the player or the Game Master wrote.

How one travels. A phone's maker gives an install an address once its holder has said yes
to notifications, which the app asks after a first ending and never before. The app hands
that address to the game. To notify, the game hands a line and the address to a push
service (Expo's), which hands them to the phone's maker. The push service answers each
send with a ticket. A quarter of an hour later the game asks what became of each ticket,
which is how it learns that an address has gone dead (the app was removed, notifications
were turned off) and stops using it.

Nothing is sent unless the maker has turned the switch on (``app_notifications``), the
account is in good standing, and its player is not in the app at that moment. One send is
one job for one phone, so a send that has to be tried again never repeats one that worked.

The push service needs no key. If the maker turns on its "enhanced security", the access
token it gives goes in the keys file as ``EXPO_ACCESS_TOKEN``, never in the settings.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from paracosm.core.commons import ANSWER, CHRONICLE, REMINDER, UNASKED_JOB
from paracosm.core.jobs import Job, Jobs, RetryLater
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_json

if TYPE_CHECKING:
    from paracosm.app import Services
    from paracosm.core.engine import Engine
    from paracosm.store.db import MainDB
    from paracosm.store.identities import TableRef

PLATFORM = "app"  # the platform whose players have phones to tell
SWITCH = "app_notifications"
PUSH_JOB = "push_send"  # one notification, to one phone
API = "https://exp.host/--/api/v2/push"
TOKEN_ENV = "EXPO_ACCESS_TOKEN"
ADDRESS_RE = re.compile(r"^Expo(?:nent)?PushToken\[[^\[\]\s]{8,200}\]$")
SHARED_TABLE = "apptable:"  # an install that plays at its account's first table (api/front.py)
MOST_PER_PLAYER = 5  # phones one account is told on
PRESENT_SECONDS = 120.0  # how lately the app must have asked for its player to be "in it"
RECEIPT_AFTER = 15 * 60.0  # the push service's own advice on when to ask after a send
RECEIPT_GIVE_UP = 86_400.0  # after a day it has forgotten the ticket
RECEIPT_BATCH = 300
TROUBLE_KEY = "push:trouble"
GONE = "DeviceNotRegistered"  # the push service's word for an address that is dead

Http = Callable[..., tuple[int, dict[str, str], Any]]


@dataclass(frozen=True)
class Kind:
    """One of the things a phone may be told. ``quiet`` is delivered without a sound and
    without lighting the screen; ``keep`` is how long it is worth delivering late."""

    line: str
    keep: int
    quiet: bool = False


KINDS: dict[str, Kind] = {
    REMINDER: Kind("push.reminder", 86_400, quiet=True),
    ANSWER: Kind("push.answer", 3 * 86_400),
    CHRONICLE: Kind("push.chronicle", 3 * 86_400),
}


@dataclass(frozen=True)
class Address:
    id: int
    token: str
    player_id: str
    install: str


class BadAddress(ValueError):
    """What the app handed over is not an address the push service gives out."""


def last_trouble(db: MainDB) -> tuple[str, float] | None:
    """The last thing the push service refused, and when, if nothing has gone through
    since: for the maker's checker."""
    kept = (db.kv_get(TROUBLE_KEY) or "").split(" ")
    if len(kept) != 2 or not kept[0]:
        return None
    try:
        return kept[0], float(kept[1])
    except ValueError:
        return None


def _error_of(part: Any) -> str:
    """The push service's name for what went wrong with one send."""
    details = part.get("details") if isinstance(part, dict) else None
    code = details.get("error") if isinstance(details, dict) else None
    return str(code or "unknown")[:60]


class Push:
    def __init__(
        self, services: Services, *, http: Http = request_json,
        env: Mapping[str, str] | None = None,
    ) -> None:  # fmt: skip
        self.svc = services
        self.http = http
        self.env = os.environ if env is None else env
        self.jobs = Jobs(services.db, services.clock)
        self.api = API
        self._lock = threading.Lock()
        self._present: dict[str, float] = {}

    def install(self, engine: Engine) -> Push:
        engine.push = self
        engine.extra_jobs[UNASKED_JOB] = self._unasked_job
        engine.extra_jobs[PUSH_JOB] = self._send_job
        return self

    def on(self) -> bool:
        return bool(self.svc.switches.get(SWITCH))

    # -- who is in the app just now ------------------------------------------------------------

    def seen(self, player_id: str) -> None:
        """The app has just asked for something as this player. Kept in memory only."""
        now = self.svc.clock.now()
        with self._lock:
            self._present[player_id] = now
            if len(self._present) > 20_000:
                since = now - PRESENT_SECONDS
                self._present = {p: at for p, at in self._present.items() if at > since}

    def present(self, player_id: str) -> bool:
        with self._lock:
            at = self._present.get(player_id)
        return at is not None and self.svc.clock.now() - at < PRESENT_SECONDS

    # -- the addresses phones have handed over -------------------------------------------------

    def register(self, player_id: str, install: str, token: str) -> None:
        """An install says where it can be told. One address an install: a new one
        replaces the old. An address a phone used under another account is this one's now."""
        token = token.strip()
        if not ADDRESS_RE.match(token):
            raise BadAddress("that is not an address a phone is told at")
        now = self.svc.clock.now()
        with self.svc.db.tx() as conn:
            conn.execute(
                "DELETE FROM push_addresses WHERE install = ? AND token != ?", (install, token)
            )
            conn.execute(
                "INSERT INTO push_addresses (token, player_id, install, created_at, seen_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(token) DO UPDATE SET "
                "player_id = excluded.player_id, install = excluded.install, "
                "seen_at = excluded.seen_at",
                (token, player_id, install, now, now),
            )
            conn.execute(
                "DELETE FROM push_addresses WHERE player_id = ? AND id NOT IN (SELECT id FROM "
                "push_addresses WHERE player_id = ? ORDER BY seen_at DESC, id DESC LIMIT ?)",
                (player_id, player_id, MOST_PER_PLAYER),
            )

    def turn_off(self, install: str) -> int:
        """This install is not to be told anything any more."""
        with self.svc.db.tx() as conn:
            cursor = conn.execute("DELETE FROM push_addresses WHERE install = ?", (install,))
        return int(cursor.rowcount or 0)

    def is_on(self, install: str) -> bool:
        found = self.svc.db.scalar("SELECT 1 FROM push_addresses WHERE install = ?", (install,))
        return found is not None

    def count(self) -> int:
        return int(self.svc.db.scalar("SELECT COUNT(*) FROM push_addresses") or 0)

    def _address(self, address_id: int) -> Address | None:
        row = self.svc.db.query_one("SELECT * FROM push_addresses WHERE id = ?", (address_id,))
        if row is None:
            return None
        return Address(int(row["id"]), str(row["token"]), str(row["player_id"]),
                       str(row["install"]))  # fmt: skip

    def at_table(self, player_id: str, table: TableRef) -> list[Address]:
        """The phones of this player that sit at this table: the install the table was
        made for, and any install of the same account that plays there too. A phone that
        keeps its own stories is not told about another phone's."""
        rows = self.svc.db.query(
            "SELECT * FROM push_addresses WHERE player_id = ? ORDER BY id", (player_id,)
        )
        found = []
        for row in rows:
            install = str(row["install"])
            sits = install == table.external_id or (
                self.svc.db.kv_get(SHARED_TABLE + install) == table.id
            )
            if sits:
                found.append(Address(int(row["id"]), str(row["token"]), player_id, install))
        return found

    def _drop(self, address_id: int, why: str) -> None:
        with self.svc.db.tx() as conn:
            gone = conn.execute("DELETE FROM push_addresses WHERE id = ?", (address_id,)).rowcount
        if gone:
            self.svc.events.log("push.dropped", why=why)

    # -- deciding to tell a phone --------------------------------------------------------------

    def _unasked_job(self, job: Job) -> None:
        """The game has spoken at a table unasked. If that table is in the app, the
        switch is on, and its player is not looking at it, each of their phones there
        gets a send of its own."""
        what = str(job.payload.get("what") or "")
        player_id = str(job.payload.get("player_id") or "")
        table = self.svc.identities.get_table(job.table_id or "")
        if what not in KINDS or table is None or table.platform != PLATFORM or not self.on():
            return
        player = self.svc.identities.get_player(player_id)
        if player is None or player.status != "active" or self.present(player_id):
            return
        for address in self.at_table(player_id, table):
            self.jobs.add(PUSH_JOB, job_id=f"push:{job.id}:{address.id}",
                          payload={"address": address.id, "what": what})  # fmt: skip

    # -- telling it ----------------------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        token = self.env.get(TOKEN_ENV, "")
        return {"Authorization": f"Bearer {token}"} if token else {}

    def message(self, token: str, what: str) -> dict[str, Any]:
        """What the push service is handed: an address and one of the game's own lines.
        Nothing else is ever put in one."""
        kind, t = KINDS[what], self.svc.strings.t
        made: dict[str, Any] = {
            "to": token,
            "title": t(f"{kind.line}.title"),
            "body": t(f"{kind.line}.body"),
            "data": {"what": what},
            "ttl": kind.keep,
            # A second of the same kind takes the place of the first on the screen.
            "collapseId": f"paracosm-{what}",
        }
        if kind.quiet:
            made["interruptionLevel"] = "passive"
        else:
            made["sound"] = "default"
        return made

    def _trouble(self, code: str) -> None:
        """Remembered for the maker's checker: the last thing the push service refused."""
        self.svc.db.kv_set(TROUBLE_KEY, f"{code} {self.svc.clock.now():.0f}")

    def _send_job(self, job: Job) -> None:
        what = str(job.payload.get("what") or "")
        try:
            address = self._address(int(job.payload.get("address") or 0))
        except (TypeError, ValueError):
            address = None
        if address is None or what not in KINDS or not self.on():
            return  # the phone said no since, or the switch was turned off
        player = self.svc.identities.get_player(address.player_id)
        if player is None or player.status != "active":
            return
        message = self.message(address.token, what)
        try:
            _, _, answer = self.http("POST", f"{self.api}/send", headers=self._headers(),
                                     body=message, timeout=15.0)  # fmt: skip
        except HttpError as refused:
            if refused.status == 429 or refused.status >= 500:
                wait = max(refused.retry_after or 0.0, 60.0 * 2 ** (job.attempts - 1))
                raise RetryLater(wait, f"the push service said {refused.status}") from None
            # It will not take this one however often it is asked.
            said = refused.json()
            errors = said.get("errors") if isinstance(said, dict) else None
            first = errors[0] if isinstance(errors, list) and errors else {}
            code = str(first.get("code") if isinstance(first, dict) else "")[:60]
            code = code or f"http_{refused.status}"
            self._trouble(code)
            self.svc.events.log("push.failed", what=what, why=code)
            return
        except (HttpTimeout, HttpUnreachable):
            raise RetryLater(60.0 * 2 ** (job.attempts - 1), "the push service is away") from None
        ticket = answer.get("data") if isinstance(answer, dict) else None
        if isinstance(ticket, list):
            ticket = ticket[0] if ticket else None
        if not isinstance(ticket, dict):
            self.svc.events.log("push.failed", what=what, why="no_ticket")
            return
        if ticket.get("status") != "ok":
            code = _error_of(ticket)
            if code == GONE:
                self._drop(address.id, "gone")
            else:
                self._trouble(code)
                self.svc.events.log("push.failed", what=what, why=code)
            return
        if ticket.get("id"):
            with self.svc.db.tx() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO push_tickets (id, address_id, sent_at) VALUES (?, ?, ?)",
                    (str(ticket["id"])[:100], address.id, self.svc.clock.now()),
                )
        if self.svc.db.kv_get(TROUBLE_KEY):
            self.svc.db.kv_set(TROUBLE_KEY, "")  # whatever was wrong has been put right
        self.svc.events.log("push.sent", player_id=address.player_id, what=what)

    # -- what became of what was sent ----------------------------------------------------------

    def check_receipts(self) -> int:
        """Ask the push service what became of the sends it took a while ago. An address
        the phone's maker calls dead is dropped. Returns how many it had an answer for."""
        db, now = self.svc.db, self.svc.clock.now()
        with db.tx() as conn:
            conn.execute("DELETE FROM push_tickets WHERE sent_at < ?", (now - RECEIPT_GIVE_UP,))
        due = db.query(
            "SELECT id, address_id FROM push_tickets WHERE sent_at <= ? ORDER BY sent_at, id "
            "LIMIT ?",
            (now - RECEIPT_AFTER, RECEIPT_BATCH * 10),
        )
        read = 0
        for start in range(0, len(due), RECEIPT_BATCH):
            rows = due[start : start + RECEIPT_BATCH]
            ids = [str(row["id"]) for row in rows]
            try:
                _, _, answer = self.http("POST", f"{self.api}/getReceipts", body={"ids": ids},
                                         headers=self._headers(), timeout=15.0)  # fmt: skip
            except (HttpError, HttpTimeout, HttpUnreachable):
                break  # asked again at the next pass
            receipts = answer.get("data") if isinstance(answer, dict) else None
            if not isinstance(receipts, dict):
                break
            for row in rows:
                receipt = receipts.get(str(row["id"]))
                if not isinstance(receipt, dict):
                    continue  # not known yet: it is asked about again, for a day
                read += 1
                with db.tx() as conn:
                    conn.execute("DELETE FROM push_tickets WHERE id = ?", (row["id"],))
                if receipt.get("status") == "ok":
                    continue
                code = _error_of(receipt)
                if code == GONE:
                    self._drop(int(row["address_id"]), "gone")
                else:
                    self._trouble(code)
                    self.svc.events.log("push.failed", why=code, at="receipt")
        return read
