"""Wiring: build the engine's services from a config, once, in one place."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from paracosm.admin.flags import Flags, Switches
from paracosm.billing.allowances import Allowances
from paracosm.billing.entitlements import Entitlements
from paracosm.billing.grants import Grants
from paracosm.billing.plans import Catalogue as PriceList
from paracosm.billing.plans import at_test_prices, load_catalogue, on_sale
from paracosm.billing.sales import Sales
from paracosm.clock import Clock, SystemClock
from paracosm.community.board import Board
from paracosm.community.daily import Daily
from paracosm.community.desk import Desk
from paracosm.community.news import News
from paracosm.community.passport import Passport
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

FREE_LINE = "free_play"
OPENED_KEY = "opened_at"  # when the doors first opened to everyone
DAY_SECONDS = 86_400.0


def free_play_budget(config: Config, db: MainDB, sales: Sales, clock: Clock) -> float:
    """What free play may cost in any 30 days.

    Until the doors have been open for the launch period it is the amount the maker set.
    After that it is a floor plus a share of the last 30 days' receipts, so that free play
    grows with the game and can never outrun it.
    """
    set_by_maker = float(config.budgets.get(FREE_LINE, 0.0))
    rules = config.section("free_play")
    launch_days = float(rules.get("launch_days", 90))
    opened = db.kv_get(OPENED_KEY)
    now = clock.now()
    if opened is None or now - float(opened) < launch_days * DAY_SECONDS:
        return set_by_maker
    floor = float(rules.get("floor_usd", 10.0))
    share = float(rules.get("share_of_receipts", 0.30))
    return round(floor + share * sales.receipts_usd(now - 30 * DAY_SECONDS), 2)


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
    board: Board
    news: News
    passport: Passport
    daily: Daily
    blocklist: Blocklist
    invites: Invites
    strings: Catalogue
    queues: TableQueues
    catalogue: PriceList
    allowances: Allowances
    entitlements: Entitlements
    sales: Sales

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
    ledger = Ledger(db, config.budgets, clk)
    flags = Flags(db, {str(k): str(v) for k, v in config.section("flags").items()})
    grants = Grants(db, clk)
    desk = Desk(db, clk)
    tiers = config.section("billing").get("tiers")
    catalogue = on_sale(load_catalogue(Path(str(tiers)) if tiers else None), config.section("sell"))
    allowances = Allowances(db, clk)
    # The payment test: 1-Star prices, and the maker as the only buyer. It is decided once,
    # at start, so that a price never changes under a checkout; and never in production.
    only_buyer: tuple[str, str] | None = None
    if config.env != "production" and switches.get("payment_test"):
        catalogue = at_test_prices(catalogue)
        only_buyer = ("telegram", str(config.owner_telegram_id or ""))
    sales = Sales(
        db, clk, catalogue, grants, allowances, identities, switches, flags, events, desk,
        only_buyer=only_buyer,
    )  # fmt: skip
    # Free play is an amount the maker sets, then a share of what comes in.
    ledger.limits[FREE_LINE] = lambda: free_play_budget(config, db, sales, clk)
    return Services(
        config=config,
        clock=clk,
        db=db,
        identities=identities,
        events=events,
        ledger=ledger,
        switches=switches,
        flags=flags,
        grants=grants,
        gate=Gate(config, identities, switches, admissions, flags),
        admissions=admissions,
        limiter=RateLimiter(clk, per_minute=int(limits.get("actions_per_minute", 20))),
        desk=desk,
        board=Board(db, clk, events),
        news=News(db, clk),
        passport=Passport(db, clk),
        daily=Daily(db, clk),
        blocklist=Blocklist(db, clk),
        invites=Invites(db, clk),
        strings=Catalogue(),
        queues=TableQueues(workers=config.workers),
        catalogue=catalogue,
        allowances=allowances,
        entitlements=Entitlements(
            catalogue, grants, allowances, ledger, config, clk, events, identities
        ),
        sales=sales,
    )
