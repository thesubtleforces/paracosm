"""Wiring: build the engine's services from a config, once, in one place."""

from __future__ import annotations

from dataclasses import dataclass

from paracosm.admin.flags import Flags, Switches
from paracosm.billing.grants import Grants
from paracosm.clock import Clock, SystemClock
from paracosm.community.desk import Desk
from paracosm.config import Config
from paracosm.core.queues import TableQueues
from paracosm.events import EventLog
from paracosm.llm.costs import Ledger
from paracosm.safety.gate import Gate
from paracosm.safety.invites import Invites
from paracosm.safety.limits import Admissions, RateLimiter
from paracosm.safety.policy import Blocklist
from paracosm.store.db import MainDB
from paracosm.store.identities import Identities
from paracosm.strings import Catalogue


@dataclass
class Services:
    config: Config
    clock: Clock
    db: MainDB
    identities: Identities
    events: EventLog
    ledger: Ledger
    switches: Switches
    flags: Flags
    grants: Grants
    gate: Gate
    admissions: Admissions
    limiter: RateLimiter
    desk: Desk
    blocklist: Blocklist
    invites: Invites
    strings: Catalogue
    queues: TableQueues

    def close(self) -> None:
        self.queues.shutdown(wait=True)
        self.db.close()


def build_services(config: Config, clock: Clock | None = None) -> Services:
    clk = clock or SystemClock()
    config.home.mkdir(parents=True, exist_ok=True)
    db = MainDB.at_home(config.home)
    identities = Identities(db, clk)
    events = EventLog(db, clk)
    switches = Switches(db, config, events)
    limits = config.section("limits")
    admissions = Admissions(db, clk, per_day=int(limits.get("new_players_per_day", 50)))
    return Services(
        config=config,
        clock=clk,
        db=db,
        identities=identities,
        events=events,
        ledger=Ledger(db, config.budgets, clk),
        switches=switches,
        flags=Flags(db, {str(k): str(v) for k, v in config.section("flags").items()}),
        grants=Grants(db, clk),
        gate=Gate(config, identities, switches, admissions),
        admissions=admissions,
        limiter=RateLimiter(clk, per_minute=int(limits.get("actions_per_minute", 20))),
        desk=Desk(db, clk),
        blocklist=Blocklist(db, clk),
        invites=Invites(db, clk),
        strings=Catalogue(),
        queues=TableQueues(workers=config.workers),
    )
