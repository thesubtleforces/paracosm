"""Orders, payments, plans that renew, and Founders.

Nothing here knows which platform took the money. A platform's own code (Telegram Stars,
later Apple) tells this module what happened: a buyer is about to pay, a charge went
through, a plan was cancelled, a renewal failed, a payment was refunded. This module
decides what that means and writes it down, in one transaction per event.

Four rules hold everywhere:

- **A charge is known by the platform's id for it.** Told twice, it counts once.
- **Access comes from a stored date**, never from "a payment was seen". Each payment for a
  plan stores the moment it is paid up to; the plan's grant runs to that moment, plus a
  short grace while a renewal may still be on its way.
- **Whatever has to be done outside the database is a job**: telling the player, asking the
  platform to stop a renewal or refund a charge. A crash between "written down" and "done"
  loses nothing.
- **The game refunds on its own only what the maker has said it may**: a charge for
  something the buyer already has.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from paracosm.admin.flags import Flags, Switches
from paracosm.billing.allowances import Allowances
from paracosm.billing.entitlements import DAYPASS, day_said
from paracosm.billing.grants import Grants
from paracosm.billing.plans import PERIOD_SECONDS, Catalogue, Plan
from paracosm.clock import Clock
from paracosm.community.desk import DESK_NOTIFY_JOB, Desk
from paracosm.core.jobs import Jobs
from paracosm.events import EventLog
from paracosm.ids import ORDER, new_id
from paracosm.store.db import MainDB
from paracosm.store.identities import Identities

PAYLOAD_VERSION = "p1"
BILL_TELL_JOB = "bill_tell"  # say something to a player about their money
PAY_STOP_JOB = "pay_stop"  # ask the platform to stop renewing a plan
PAY_REFUND_JOB = "pay_refund"  # ask the platform to give a payment back
LIVE = ("active", "cancelled", "failed")  # a plan the player still has
RENEWING = ("active", "failed")  # a renewal may still arrive: the grace applies
# A plan whose renewal failed is over at the platform. It does not stand in the way of
# buying again; one that is running, or running out, does.
IN_THE_WAY = ("active", "cancelled")
REMIND_AHEAD_SECONDS = 3 * 86_400.0
REFUND_WINDOW_SECONDS = 72 * 3600.0
DAY_SECONDS = 86_400.0
REFUNDS_FLAG = "refunds"
MAX_REFUNDS_FOR_ONE_OFFS = 2
SOURCES = {"telegram": "stars", "apple": "apple", "google": "google"}
# Platforms where the store, not the game, takes the money and decides everything about
# it: the game is told what a buyer holds and writes that down.
STORES = ("apple", "google")
STORE_STATES = ("active", "cancelled", "failed", "ended", "refunded")
GONE = "gone"  # in place of a deleted account's id, on the money records that must be kept
CREDIT_PRODUCTS = ("chronicle", "walk")


class NotForSale(Exception):
    """The product does not exist or is switched off in the price list."""


@dataclass(frozen=True)
class Order:
    id: str
    player_id: str
    product: str
    platform: str
    stars: int
    status: str
    link: str | None
    created_at: float
    paid_at: float | None
    charge_id: str | None

    @property
    def payload(self) -> str:
        return make_payload(self.id, self.product)


@dataclass(frozen=True)
class Payment:
    charge_id: str
    platform: str
    player_id: str | None
    external_user_id: str
    product: str
    order_id: str | None
    payload: str
    stars: int
    usd_received: float
    paid_at: float
    kind: str
    expires_at: float | None
    found_by: str
    refund_asked_at: float | None
    refund_reason: str | None
    refunded_at: float | None


@dataclass(frozen=True)
class Subscription:
    id: str
    player_id: str
    platform: str
    external_user_id: str
    product: str
    payload: str
    stars: int
    status: str
    started_at: float
    expires_at: float
    credit_days: int
    first_charge_id: str
    last_charge_id: str
    grant_id: str
    change_to: str | None
    stop_asked_at: float | None
    reminded_for: float | None
    updated_at: float

    @property
    def live(self) -> bool:
        return self.status in LIVE


@dataclass(frozen=True)
class Founder:
    number: int
    player_id: str
    source: str
    prices: dict[str, int]
    joined_at: float
    lock_lost_at: float | None


@dataclass(frozen=True)
class Answer:
    """What to say to a buyer who is about to pay."""

    ok: bool
    key: str = ""  # a line from the text catalogue when the answer is no
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Paid:
    """What a payment turned out to be."""

    new: bool  # False when this charge was already written down
    kind: str = ""  # first | renewal | once | duplicate | unknown
    player_id: str | None = None
    product: str = ""


def make_payload(order_id: str, product: str) -> str:
    """What the platform carries for us with a payment. It says which order and which
    product, so a payment can be understood even if the order's own row is gone."""
    return f"{PAYLOAD_VERSION}:{order_id}:{product}"


def parse_payload(payload: str) -> tuple[str, str] | None:
    parts = str(payload).split(":", 2)
    if len(parts) != 3 or parts[0] != PAYLOAD_VERSION or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def _order(row: sqlite3.Row) -> Order:
    return Order(
        row["id"], row["player_id"], row["product"], row["platform"], int(row["stars"]),
        row["status"], row["link"], row["created_at"], row["paid_at"], row["charge_id"],
    )  # fmt: skip


def _payment(row: sqlite3.Row) -> Payment:
    return Payment(
        row["charge_id"], row["platform"], row["player_id"], row["external_user_id"],
        row["product"], row["order_id"], row["payload"], int(row["stars"]),
        float(row["usd_received"]), row["paid_at"], row["kind"], row["expires_at"],
        row["found_by"], row["refund_asked_at"], row["refund_reason"], row["refunded_at"],
    )  # fmt: skip


def _subscription(row: sqlite3.Row) -> Subscription:
    return Subscription(
        row["id"], row["player_id"], row["platform"], row["external_user_id"], row["product"],
        row["payload"], int(row["stars"]), row["status"], row["started_at"], row["expires_at"],
        int(row["credit_days"]), row["first_charge_id"], row["last_charge_id"], row["grant_id"],
        row["change_to"], row["stop_asked_at"], row["reminded_for"], row["updated_at"],
    )  # fmt: skip


class Sales:
    def __init__(
        self,
        db: MainDB,
        clock: Clock,
        catalogue: Catalogue,
        grants: Grants,
        allowances: Allowances,
        identities: Identities,
        switches: Switches,
        flags: Flags,
        events: EventLog,
        desk: Desk,
        *,
        only_buyer: tuple[str, str] | None = None,
    ) -> None:
        self.db = db
        self.clock = clock
        # Set only during the payment test: the one account (platform, id) that may buy.
        self.only_buyer = only_buyer
        self.catalogue = catalogue
        self.grants = grants
        self.allowances = allowances
        self.identities = identities
        self.switches = switches
        self.flags = flags
        self.events = events
        self.desk = desk
        self.jobs = Jobs(db, clock)

    # -- reading -------------------------------------------------------------------------------

    @property
    def testing(self) -> bool:
        """The payment test is on: every price is 1 Star and one account may buy."""
        return self.only_buyer is not None

    def may_buy(self, player_id: str | None) -> bool:
        """Outside the payment test, anyone the shop is open to. During it, the maker."""
        if self.only_buyer is None:
            return True
        platform, external_id = self.only_buyer
        buyer = self.identities.find_player(platform, external_id) if external_id else None
        return buyer is not None and player_id is not None and buyer.id == player_id

    def open_for_business(self) -> bool:
        selling = self.testing or self.switches.get("payments_enabled")
        return selling and not self.switches.get("sales_stopped")

    def order(self, order_id: str) -> Order | None:
        row = self.db.query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
        return _order(row) if row else None

    def payment(self, charge_id: str) -> Payment | None:
        row = self.db.query_one("SELECT * FROM payments WHERE charge_id = ?", (charge_id,))
        return _payment(row) if row else None

    def payments(self, player_id: str | None = None, since: float = 0.0) -> list[Payment]:
        sql = "SELECT * FROM payments WHERE paid_at >= ?"
        params: list[object] = [since]
        if player_id is not None:
            sql += " AND player_id = ?"
            params.append(player_id)
        return [_payment(r) for r in self.db.query(sql + " ORDER BY paid_at, charge_id", params)]

    def subscription(self, subscription_id: str) -> Subscription | None:
        row = self.db.query_one("SELECT * FROM subscriptions WHERE id = ?", (subscription_id,))
        return _subscription(row) if row else None

    def subscription_by_payload(
        self, platform: str, external_user_id: str | int, payload: str
    ) -> Subscription | None:
        row = self.db.query_one(
            "SELECT * FROM subscriptions WHERE platform = ? AND external_user_id = ? "
            "AND payload = ?",
            (platform, str(external_user_id), payload),
        )
        return _subscription(row) if row else None

    def subscriptions(self, player_id: str, *, live: bool = False) -> list[Subscription]:
        rows = self.db.query(
            "SELECT * FROM subscriptions WHERE player_id = ? ORDER BY started_at, id", (player_id,)
        )
        subs = [_subscription(r) for r in rows]
        return [s for s in subs if s.live] if live else subs

    def current(self, player_id: str, statuses: tuple[str, ...] = LIVE) -> Subscription | None:
        """The plan a player is paying for now: the biggest of those they still have."""
        live = [s for s in self.subscriptions(player_id) if s.status in statuses]
        if not live:
            return None
        return max(live, key=lambda s: (self._rank(s.product), s.expires_at))

    def receipts_usd(self, since: float) -> float:
        """What has come in since a moment, less what was given back, in dollars."""
        return float(
            self.db.scalar(
                "SELECT COALESCE(SUM(usd_received), 0) FROM payments "
                "WHERE paid_at >= ? AND refunded_at IS NULL AND refund_asked_at IS NULL",
                (since,),
            )
            or 0.0
        )

    def _rank(self, product: str) -> int:
        plan = self.catalogue.plan(product)
        return plan.rank if plan else 0

    def access_until(self, sub: Subscription) -> float:
        """When a plan's access ends: what is paid for, days owed after an outage, and a
        short grace while a renewal may still arrive."""
        grace = self.catalogue.grace_seconds if sub.status in RENEWING else 0.0
        return sub.expires_at + sub.credit_days * DAY_SECONDS + grace

    # -- Founders ----------------------------------------------------------------------------

    def founder(self, player_id: str) -> Founder | None:
        row = self.db.query_one("SELECT * FROM founders WHERE player_id = ?", (player_id,))
        if row is None:
            return None
        return Founder(
            int(row["number"]), row["player_id"], row["source"], json.loads(row["prices"] or "{}"),
            row["joined_at"], row["lock_lost_at"],
        )  # fmt: skip

    def founders(self) -> list[Founder]:
        rows = self.db.query("SELECT player_id FROM founders ORDER BY number")
        found = [self.founder(str(r["player_id"])) for r in rows]
        return [f for f in found if f is not None]

    def enrol_founder(self, player_id: str, source: str) -> Founder | None:
        """Give a player a Founder number. Pilot players are enrolled by the maker; payers
        are enrolled as they pay, while there are numbers left for payers."""
        existing = self.founder(player_id)
        if existing is not None:
            return existing
        with self.db.tx() as conn:
            if source == "payer":
                taken = conn.execute(
                    "SELECT COUNT(*) FROM founders WHERE source = 'payer'"
                ).fetchone()[0]
                if int(taken) >= self.catalogue.founders:
                    return None
            prices = {plan.id: plan.stars for plan in self.catalogue.plans.values()}
            conn.execute(
                "INSERT OR IGNORE INTO founders (player_id, source, prices, joined_at) "
                "VALUES (?, ?, ?, ?)",
                (player_id, source, json.dumps(prices, sort_keys=True), self.clock.now()),
            )
        self.grants.give(player_id, "founder", "founder", grant_id=f"founder:{player_id}")
        return self.founder(player_id)

    def price_for(self, player_id: str, product: str) -> int | None:
        """What a product costs this player now. A Founder keeps the price list of the
        day they joined, until a plan of theirs lapses."""
        price = self.catalogue.price(product)
        if price is None:
            return None
        founder = self.founder(player_id)
        if founder is not None and founder.lock_lost_at is None:
            kept = founder.prices.get(product)
            if isinstance(kept, int) and 0 < kept < price:
                return kept
        return price

    def _lock_lost(self, conn: sqlite3.Connection, player_id: str) -> None:
        """A Founder's kept prices end when they no longer have any plan."""
        still = conn.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE player_id = ? AND status IN (?, ?, ?)",
            (player_id, *LIVE),
        ).fetchone()[0]
        if not int(still):
            conn.execute(
                "UPDATE founders SET lock_lost_at = COALESCE(lock_lost_at, ?) WHERE player_id = ?",
                (self.clock.now(), player_id),
            )

    # -- telling people, and asking the platform ---------------------------------------------

    def tell(
        self,
        player_id: str,
        key: str,
        *,
        job_id: str,
        buttons: Sequence[tuple[str, str]] = (),
        **values: Any,
    ) -> None:
        """Queue a message to a player, in their own chat, behind whatever their story is
        doing. ``job_id`` makes it once. ``buttons`` are (words, what tapping it means)."""
        payload: dict[str, Any] = {"player_id": player_id, "key": key, "values": values}
        if buttons:
            payload["buttons"] = [list(pair) for pair in buttons]
        self.jobs.add(BILL_TELL_JOB, payload=payload, job_id=job_id, priority=3)

    def _ask_stop(self, sub: Subscription) -> None:
        self.jobs.add(
            PAY_STOP_JOB, payload={"platform": sub.platform, "subscription_id": sub.id},
            job_id=f"stop:{sub.id}", priority=3,
        )  # fmt: skip

    def _ask_stop_charge(self, platform: str, external_user_id: str, charge_id: str) -> None:
        """Stop a plan the platform began that we never took on (a second charge)."""
        self.jobs.add(
            PAY_STOP_JOB,
            payload={"platform": platform, "external_user_id": external_user_id,
                     "charge_id": charge_id},
            job_id=f"stop:charge:{charge_id}", priority=3,
        )  # fmt: skip

    def _ask_refund(self, platform: str, charge_id: str) -> None:
        self.jobs.add(
            PAY_REFUND_JOB, payload={"platform": platform, "charge_id": charge_id},
            job_id=f"refund:{charge_id}", priority=2,
        )  # fmt: skip

    def _note(self, player_id: str | None, text: str, **context: Any) -> None:
        """Put something about a payment on the maker's desk, with a deadline."""
        tables = self.identities.private_tables_of(player_id) if player_id else []
        item = self.desk.open(
            "payment", player_id=player_id, table_id=tables[0] if tables else None,
            text=text, context={"from": "the game itself", **context},
        )  # fmt: skip
        self.jobs.add(DESK_NOTIFY_JOB, payload={"item_id": item.id}, job_id=f"desk:{item.id}")

    # -- an order ----------------------------------------------------------------------------

    def open_order(
        self, player_id: str, product: str, platform: str, *, order_id: str | None = None
    ) -> Order:
        """Write down that a player wants to buy something, at the price it has for them
        now. Asking again with the same ``order_id`` returns the same order."""
        if not self.catalogue.on_sale_now(product) or not self.may_buy(player_id):
            raise NotForSale(product)
        price = self.price_for(player_id, product)
        assert price is not None
        oid = order_id or new_id(ORDER)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO orders (id, player_id, product, platform, stars, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (oid, player_id, product, platform, price, self.clock.now()),
            )
        self.events.log(
            "purchase.started", player_id=player_id, product=product, stars=price,
            platform=platform, idem=f"order:{oid}",
        )  # fmt: skip
        order = self.order(oid)
        assert order is not None
        return order

    def set_link(self, order_id: str, link: str) -> None:
        with self.db.tx() as conn:
            conn.execute("UPDATE orders SET link = ? WHERE id = ?", (link, order_id))

    # -- "may this buyer pay?" ---------------------------------------------------------------

    def check(
        self,
        platform: str,
        external_user_id: str | int,
        payload: str,
        stars: int,
        *,
        currency: str = "XTR",
    ) -> Answer:
        """Answer a buyer who has pressed Pay. Nothing has been charged yet, and this is
        the only chance to say no."""
        answer = self._check(platform, str(external_user_id), payload, int(stars), currency)
        if not answer.ok:
            player = self.identities.find_player(platform, external_user_id)
            self.events.log(
                "purchase.refused", player_id=player.id if player else None, reason=answer.key
            )
        return answer

    def _check(
        self, platform: str, external_user_id: str, payload: str, stars: int, currency: str
    ) -> Answer:
        # While the shop is closed, "closed" is the answer to everything but a renewal.
        closed = not self.open_for_business()
        parsed = parse_payload(payload)
        order = self.order(parsed[0]) if parsed else None
        if parsed is None or order is None or order.product != parsed[1] or currency != "XTR":
            return Answer(False, "billing.closed" if closed else "billing.out_of_date")
        payer = self.identities.find_player(platform, external_user_id)
        if payer is None or payer.id != order.player_id:
            return Answer(False, "billing.closed" if closed else "billing.not_yours")
        if payer.status != "active":
            return Answer(False, "billing.closed" if closed else "billing.account_paused")
        product = order.product
        name = self.catalogue.name(product)
        held = self.subscription_by_payload(platform, external_user_id, payload)
        if held is not None and held.live:
            # A renewal of a plan they have. It keeps the price it was bought at, and it
            # goes through even while new sales are stopped: refusing it would end a plan
            # its holder did nothing to lose.
            return Answer(True) if stars == held.stars else Answer(False, "billing.out_of_date")
        if closed or not self.may_buy(payer.id):
            return Answer(False, "billing.closed")
        if not self.catalogue.on_sale_now(product):
            return Answer(False, "billing.not_for_sale", {"name": name})
        if stars != order.stars or stars != self.price_for(payer.id, product):
            return Answer(False, "billing.price_changed")
        if order.status == "paid":
            return Answer(False, "billing.already_paid")
        plan = self.catalogue.plan(product) if self.catalogue.is_plan(product) else None
        if plan is None:
            refunds = int(self.flags.get(payer.id, REFUNDS_FLAG) or 0)
            if refunds >= MAX_REFUNDS_FOR_ONE_OFFS:
                return Answer(False, "billing.no_more_one_offs")
            return Answer(True)
        current = self.current(payer.id, IN_THE_WAY)
        if current is not None and current.platform != platform:
            # A plan bought somewhere else cannot be changed from here: buying another
            # would leave them paying for two.
            values = {"name": self.catalogue.name(current.product)}
            return Answer(False, "billing.have_elsewhere", values)
        if current is not None and self._rank(current.product) >= plan.rank:
            values = {
                "name": self.catalogue.name(current.product),
                "date": day_said(current.expires_at),
            }
            same = current.product == product
            return Answer(False, "billing.already_have" if same else "billing.have_bigger", values)
        return Answer(True)

    # -- a charge went through ------------------------------------------------------------

    def paid(
        self,
        platform: str,
        external_user_id: str | int,
        charge_id: str,
        payload: str,
        stars: int,
        *,
        paid_at: float | None = None,
        expires_at: float | None = None,
        first: bool | None = None,
        found_by: str = "update",
    ) -> Paid:
        """Write a charge down and give what it paid for. Safe to call again for the same
        charge: the second call changes nothing.

        ``first`` is what the platform says about a plan's charge, when it says: True for
        the charge that began a plan, False for a renewal."""
        ext = str(external_user_id)
        now = self.clock.now()
        when = now if paid_at is None else float(paid_at)
        with self.db.tx() as conn:
            if conn.execute("SELECT 1 FROM payments WHERE charge_id = ?", (charge_id,)).fetchone():
                return Paid(new=False)
            parsed = parse_payload(payload)
            order = self.order(parsed[0]) if parsed else None
            product = parsed[1] if parsed else "unknown"
            payer = self.identities.find_player(platform, ext)
            # Whoever paid gets what was paid for. A payer the game does not know (an
            # account since deleted) is given nothing, and the maker is told.
            player_id = payer.id if payer else None
            usd = round(int(stars) * self.catalogue.usd_per_star, 4)

            def write(kind: str, paid_to: float | None = None, refund: str | None = None) -> None:
                conn.execute(
                    "INSERT INTO payments (charge_id, platform, player_id, external_user_id, "
                    "product, order_id, payload, stars, usd_received, paid_at, kind, expires_at, "
                    "found_by, refund_asked_at, refund_reason) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (charge_id, platform, player_id, ext, product, order.id if order else None,
                     payload, int(stars), usd, when, kind, paid_to, found_by,
                     now if refund else None, refund),
                )  # fmt: skip

            def duplicate(why: str, name: str) -> Paid:
                # Something they already have: the maker has said this may go straight back.
                write("duplicate", refund=why)
                self._ask_refund(platform, charge_id)
                if self.catalogue.is_plan(product):
                    self._ask_stop_charge(platform, ext, charge_id)  # it must not renew
                if player_id:
                    self.tell(player_id, "billing.duplicate", job_id=f"tell:dup:{charge_id}",
                              name=name, stars=int(stars))  # fmt: skip
                self._note(player_id, f"A charge for something already held ({why}) is being "
                           f"refunded on its own: {charge_id}", charge=charge_id)  # fmt: skip
                return Paid(True, "duplicate", player_id, product)

            if player_id is None or not self._known(product):
                write("unknown")
                self._note(
                    player_id,
                    f"A payment arrived that the game could not place: {int(stars)} Stars, "
                    f"charge {charge_id}. Nothing was given for it. It may need refunding.",
                    charge=charge_id,
                )
                return Paid(True, "unknown", player_id, product)

            name = self.catalogue.name(product)
            if not self.catalogue.is_plan(product):
                if order is not None and order.status == "paid" and order.charge_id != charge_id:
                    return duplicate("this order was already paid", name)
                write("once")
                self._deliver_once(player_id, product, charge_id, when)
                self._order_paid(conn, order, charge_id, when)
                self.events.log(
                    "purchase.completed", player_id=player_id, product=product, stars=int(stars),
                    kind="once", platform=platform, idem=f"paid:{charge_id}",
                )  # fmt: skip
                self.tell(player_id, f"billing.thanks_{product}", job_id=f"tell:paid:{charge_id}",
                          name=name, stars=int(stars))  # fmt: skip
                return Paid(True, "once", player_id, product)

            plan = self.catalogue.plan(product)
            assert plan is not None
            paid_to = float(expires_at) if expires_at else when + PERIOD_SECONDS
            sub = self.subscription_by_payload(platform, ext, payload)
            if sub is not None:
                if sub.status == "refunded":
                    return duplicate("a renewal of a plan that was refunded", name)
                if first is True and sub.status in IN_THE_WAY:
                    return duplicate("the same plan was bought a second time", name)
                write("renewal", paid_to)
                self._renewed(conn, sub, charge_id, when, paid_to)
                return Paid(True, "renewal", player_id, product)
            current = self.current(player_id, IN_THE_WAY)
            if current is not None and self._rank(current.product) >= plan.rank:
                return duplicate(f"they already have {self.catalogue.name(current.product)}", name)
            write("first", paid_to)
            self._started(conn, player_id, platform, ext, plan, payload, int(stars), charge_id,
                          when, paid_to, current)  # fmt: skip
            self._order_paid(conn, order, charge_id, when)
            return Paid(True, "first", player_id, product)

    def _known(self, product: str) -> bool:
        return (
            self.catalogue.plan(product) is not None
            if self.catalogue.is_plan(product)
            else (self.catalogue.product(product) is not None)
        )

    @staticmethod
    def _order_paid(
        conn: sqlite3.Connection, order: Order | None, charge_id: str, when: float
    ) -> None:
        if order is not None:
            conn.execute(
                "UPDATE orders SET status = 'paid', paid_at = COALESCE(paid_at, ?), "
                "charge_id = COALESCE(charge_id, ?) WHERE id = ?",
                (when, charge_id, order.id),
            )

    def _deliver_once(
        self, player_id: str, product: str, charge_id: str, when: float, source: str = "stars"
    ) -> None:
        if product in CREDIT_PRODUCTS:
            self.allowances.add_credit(charge_id, player_id, product)
        elif product == DAYPASS:
            item = self.catalogue.product(DAYPASS)
            hours = float((item.details if item else {}).get("hours", 24))
            self.grants.give(
                player_id, DAYPASS, source, starts_at=when, expires_at=when + hours * 3600,
                meta={"charge": charge_id}, grant_id=f"pay:{charge_id}",
            )  # fmt: skip

    def _started(
        self,
        conn: sqlite3.Connection,
        player_id: str,
        platform: str,
        ext: str,
        plan: Plan,
        payload: str,
        stars: int,
        charge_id: str,
        when: float,
        paid_to: float,
        smaller: Subscription | None,
    ) -> None:
        """A plan begins."""
        sub_id = new_id("sb")
        grant_id = f"sub:{sub_id}"
        # A plan whose renewal failed is replaced by this one, not kept beside it.
        conn.execute(
            "UPDATE subscriptions SET status = 'ended', updated_at = ? "
            "WHERE player_id = ? AND status = 'failed'",
            (self.clock.now(), player_id),
        )
        conn.execute(
            "INSERT INTO subscriptions (id, player_id, platform, external_user_id, product, "
            "payload, stars, status, started_at, expires_at, first_charge_id, last_charge_id, "
            "grant_id, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)",
            (sub_id, player_id, platform, ext, plan.id, payload, stars, when, paid_to, charge_id,
             charge_id, grant_id, self.clock.now()),
        )  # fmt: skip
        self.grants.give(
            player_id, plan.id, SOURCES.get(platform, "stars"), starts_at=when,
            expires_at=paid_to + self.catalogue.grace_seconds,
            meta={"subscription": sub_id, "period_start": when, "period_end": paid_to},
            grant_id=grant_id,
        )  # fmt: skip
        if smaller is not None:
            # An upgrade: the bigger plan starts now, and the smaller one stops renewing.
            conn.execute(
                "UPDATE subscriptions SET stop_asked_at = ?, updated_at = ? WHERE id = ?",
                (self.clock.now(), self.clock.now(), smaller.id),
            )
            self._ask_stop(smaller)
            last = self.payment(smaller.last_charge_id)
            if last is not None and when - last.paid_at <= REFUND_WINDOW_SECONDS:
                self._note(
                    player_id,
                    f"They moved up to {plan.name} within three days of paying for "
                    f"{self.catalogue.name(smaller.product)}. That earlier charge could be "
                    f"given back: paracosm refund {smaller.last_charge_id}",
                    charge=smaller.last_charge_id,
                )
        # A 1-Star test purchase earns no Founder number, and locks no price.
        founder = None if self.testing else self.enrol_founder(player_id, "payer")
        self.events.log(
            "purchase.completed", player_id=player_id, product=plan.id, stars=stars,
            kind="upgrade" if smaller is not None else "first", platform=platform,
            founder=founder.number if founder else None, idem=f"paid:{charge_id}",
        )  # fmt: skip
        key = "billing.thanks_plan_founder" if founder else "billing.thanks_plan"
        self.tell(
            player_id, key, job_id=f"tell:paid:{charge_id}", name=plan.name, stars=stars,
            date=day_said(paid_to), number=founder.number if founder else 0,
        )  # fmt: skip

    def _renewed(
        self, conn: sqlite3.Connection, sub: Subscription, charge_id: str, when: float,
        paid_to: float,
    ) -> None:  # fmt: skip
        paid_to = max(paid_to, sub.expires_at)
        conn.execute(
            "UPDATE subscriptions SET status = 'active', expires_at = ?, last_charge_id = ?, "
            "stop_asked_at = NULL, change_to = NULL, updated_at = ? WHERE id = ?",
            (paid_to, charge_id, self.clock.now(), sub.id),
        )
        fresh = self.subscription(sub.id)
        assert fresh is not None
        grant = self.grants.get(sub.grant_id)
        meta: dict[str, Any] = dict(grant.meta) if grant else {"subscription": sub.id}
        # The new month begins where the old one ended, however late the payment came.
        meta.update({"period_start": paid_to - PERIOD_SECONDS, "period_end": paid_to})
        self.grants.amend(sub.grant_id, expires_at=self.access_until(fresh), meta=meta)
        self.events.log(
            "subscription.renewed", player_id=sub.player_id, product=sub.product,
            stars=sub.stars, idem=f"paid:{charge_id}",
        )  # fmt: skip
        self.tell(
            sub.player_id, "billing.renewed", job_id=f"tell:paid:{charge_id}",
            name=self.catalogue.name(sub.product), stars=sub.stars, date=day_said(paid_to),
        )  # fmt: skip

    # -- a plan changed at the platform ----------------------------------------------------

    def subscription_changed(
        self, platform: str, external_user_id: str | int, payload: str, state: str
    ) -> Subscription | None:
        """The platform says a plan was cancelled, turned back on, or failed to renew."""
        sub = self.subscription_by_payload(platform, external_user_id, payload)
        if sub is None or not sub.live:
            return None
        status = {"canceled": "cancelled", "cancelled": "cancelled", "active": "active",
                  "failed": "failed"}.get(state)  # fmt: skip
        if status is None or status == sub.status:
            return sub
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE subscriptions SET status = ?, updated_at = ? WHERE id = ?",
                (status, self.clock.now(), sub.id),
            )
        fresh = self.subscription(sub.id)
        assert fresh is not None
        self.grants.amend(sub.grant_id, expires_at=self.access_until(fresh))
        name, date = self.catalogue.name(sub.product), day_said(sub.expires_at)
        stamp = f"{sub.id}:{status}:{sub.expires_at:.0f}"
        if status == "cancelled":
            self.events.log("subscription.cancelled", player_id=sub.player_id,
                            product=sub.product, idem=f"sub:{stamp}")  # fmt: skip
            if sub.stop_asked_at is None:  # they did it themselves: say what it means
                self.tell(sub.player_id, "billing.cancelled", job_id=f"tell:{stamp}",
                          name=name, date=date)  # fmt: skip
        elif status == "failed":
            self.events.log("subscription.failed", player_id=sub.player_id,
                            product=sub.product, idem=f"sub:{stamp}")  # fmt: skip
            self.tell(sub.player_id, "billing.renewal_failed", job_id=f"tell:{stamp}",
                      name=name, date=day_said(self.access_until(fresh)))  # fmt: skip
        else:
            self.tell(sub.player_id, "billing.resumed", job_id=f"tell:{stamp}",
                      name=name, date=date, stars=sub.stars)  # fmt: skip
        return fresh

    def ask_stop(self, subscription_id: str, *, change_to: str | None = None) -> bool:
        """The player asked us to stop a plan renewing, or to move to a smaller one when
        this one ends."""
        sub = self.subscription(subscription_id)
        if sub is None or not sub.live:
            return False
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE subscriptions SET stop_asked_at = ?, change_to = ?, updated_at = ? "
                "WHERE id = ?",
                (self.clock.now(), change_to, self.clock.now(), sub.id),
            )
        self._ask_stop(sub)
        return True

    def stopped(self, subscription_id: str) -> None:
        """The platform has confirmed that a plan will not renew."""
        sub = self.subscription(subscription_id)
        if sub is None or sub.status not in RENEWING:
            return
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE subscriptions SET status = 'cancelled', updated_at = ? WHERE id = ?",
                (self.clock.now(), sub.id),
            )
        fresh = self.subscription(sub.id)
        assert fresh is not None
        self.grants.amend(sub.grant_id, expires_at=self.access_until(fresh))
        self.events.log(
            "subscription.cancelled", player_id=sub.player_id, product=sub.product,
            idem=f"sub:{sub.id}:cancelled:{sub.expires_at:.0f}",
        )  # fmt: skip

    # -- money given back --------------------------------------------------------------------

    def ask_refund(self, charge_id: str, reason: str) -> Payment | None:
        """The maker has decided to give a payment back. The platform is asked by a job."""
        payment = self.payment(charge_id)
        if payment is None or payment.refunded_at is not None:
            return payment
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE payments SET refund_asked_at = COALESCE(refund_asked_at, ?), "
                "refund_reason = COALESCE(refund_reason, ?) WHERE charge_id = ?",
                (self.clock.now(), reason, charge_id),
            )
        self._ask_refund(payment.platform, charge_id)
        return self.payment(charge_id)

    def refunded(self, platform: str, charge_id: str, at: float | None = None) -> bool:
        """A payment was given back. What it paid for ends now. True the first time.

        Word of one refund can come twice at once (a notice, and the asking it leads to).
        What the books hold is read inside the transaction that writes, so the second to
        arrive finds it done."""
        when = self.clock.now() if at is None else float(at)
        with self.db.tx() as conn:
            payment = self.payment(charge_id)
            if payment is None or payment.refunded_at is not None:
                return False
            player_id = payment.player_id
            conn.execute(
                "UPDATE payments SET refunded_at = ? WHERE charge_id = ?", (when, charge_id)
            )
            if payment.kind in ("first", "renewal"):
                row = conn.execute(
                    "SELECT * FROM subscriptions WHERE platform = ? AND external_user_id = ? "
                    "AND payload = ?",
                    (payment.platform, payment.external_user_id, payment.payload),
                ).fetchone()
                sub = _subscription(row) if row else None
                if sub is not None and sub.status != "refunded":
                    was_renewing = sub.status in RENEWING
                    conn.execute(
                        "UPDATE subscriptions SET status = 'refunded', updated_at = ? WHERE id = ?",
                        (self.clock.now(), sub.id),
                    )
                    self.grants.revoke(sub.grant_id)
                    if was_renewing:
                        self._ask_stop(sub)  # a refunded plan must not charge again
                    self._lock_lost(conn, sub.player_id)
            elif payment.kind == "once":
                if payment.product in CREDIT_PRODUCTS:
                    self.allowances.revoke_credit(charge_id)
                else:
                    self.grants.revoke(f"pay:{charge_id}")
            if player_id and payment.kind != "duplicate" and not self.testing:
                count = int(self.flags.get(player_id, REFUNDS_FLAG) or 0) + 1
                conn.execute(
                    "INSERT INTO player_flags (player_id, flag, value) VALUES (?, ?, ?) "
                    "ON CONFLICT(player_id, flag) DO UPDATE SET value = excluded.value",
                    (player_id, REFUNDS_FLAG, str(count)),
                )
        self.events.log(
            "purchase.refunded", player_id=player_id, product=payment.product,
            stars=payment.stars, kind=payment.kind, idem=f"refund:{charge_id}",
        )  # fmt: skip
        if player_id and payment.kind != "duplicate":
            key = "billing.store_refunded" if payment.platform in STORES else "billing.refunded"
            self.tell(
                player_id, key, job_id=f"tell:refund:{charge_id}",
                name=self.catalogue.name(payment.product), stars=payment.stars,
            )  # fmt: skip
        return True

    # -- a store's own word ------------------------------------------------------------------

    def _write_store_payment(
        self, conn: sqlite3.Connection, platform: str, store_user: str, player_id: str,
        product: str, store_product: str, charge_id: str, kind: str, paid_at: float,
        expires_at: float | None, usd: float, found_by: str,
    ) -> None:  # fmt: skip
        conn.execute(
            "INSERT OR IGNORE INTO payments (charge_id, platform, player_id, external_user_id, "
            "product, order_id, payload, stars, usd_received, paid_at, kind, expires_at, "
            "found_by) VALUES (?, ?, ?, ?, ?, NULL, ?, 0, ?, ?, ?, ?, ?)",
            (charge_id, platform, player_id, store_user, product, store_product, usd, paid_at,
             kind, expires_at, found_by),
        )  # fmt: skip

    def store_plan(
        self, platform: str, store_user: str, plan_id: str, store_product: str, *,
        charge_id: str, paid_at: float, expires_at: float, state: str,
        grace_until: float | None = None, usd: float | None = None, counts: bool = True,
        refunded_at: float | None = None, found_by: str = "sync",
    ) -> Subscription | None:  # fmt: skip
        """A store says what a buyer holds of one plan, now. Make the books say the same.

        With Stars the game is asked before a buyer pays, and can say no. A store asks
        nobody: it has already decided. So this is never told "a renewal happened". It is
        told the whole present state of one plan (the latest charge, what it is paid up
        to, whether it will renew), and it can be told the same thing twice, or late, or
        after something newer, and leave the books right.

        ``counts`` is False for a purchase in the store's sandbox: it gives what it would
        give and is worth nothing."""
        player = self.identities.find_player(platform, store_user)
        plan = self.catalogue.plan(plan_id)
        if player is None or plan is None or state not in STORE_STATES:
            return None
        now = self.clock.now()
        worth = round(max(0.0, usd), 4) if (usd is not None and counts) else None
        estimate = round(plan.usd * 0.85, 4) if counts else 0.0
        live_state = "active" if state == "refunded" else state
        # Two askers can arrive at once: the app, just after a purchase, and the notice of
        # that same purchase. What the books hold is read inside the transaction that
        # writes, so the second finds what the first wrote, and not what was there before.
        with self.db.tx() as conn:
            sub = self.subscription_by_payload(platform, store_user, store_product)
            seen = self.payment(charge_id)
            if sub is None and seen is None and state in ("ended", "refunded"):
                return None  # over before the game ever saw it: there is nothing to write down
            first = sub is None
            held_before = self.current(player.id, IN_THE_WAY)
            was = sub.status if sub is not None else ""
            longer = sub is None or expires_at > sub.expires_at
            if seen is None:
                self._write_store_payment(
                    conn, platform, store_user, player.id, plan.id, store_product, charge_id,
                    "first" if first else "renewal", paid_at, expires_at,
                    worth if worth is not None else estimate,
                    found_by if counts else "sandbox",
                )  # fmt: skip
            elif worth is not None and seen.refunded_at is None:
                # The same charge, now with the store's own figure in place of the estimate.
                conn.execute(
                    "UPDATE payments SET usd_received = ? WHERE charge_id = ?", (worth, charge_id)
                )
            if sub is None:
                sub_id = new_id("sb")
                conn.execute(
                    "INSERT INTO subscriptions (id, player_id, platform, external_user_id, "
                    "product, payload, stars, status, started_at, expires_at, first_charge_id, "
                    "last_charge_id, grant_id, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)",
                    (sub_id, player.id, platform, store_user, plan.id, store_product, live_state,
                     paid_at, expires_at, charge_id, charge_id, f"sub:{sub_id}", now),
                )  # fmt: skip
            else:
                sub_id = sub.id
                if state != "refunded":
                    conn.execute(
                        "UPDATE subscriptions SET status = ?, expires_at = ?, last_charge_id = ?, "
                        "updated_at = ? WHERE id = ?",
                        (state, expires_at, charge_id, now, sub.id),
                    )
            fresh = self.subscription(sub_id)
            assert fresh is not None
            until = self.access_until(fresh)
            if state == "failed" and grace_until is not None:
                # The store's own grace while it tries the charge again, if it is longer.
                until = max(until, grace_until + fresh.credit_days * DAY_SECONDS)
            meta = {"subscription": sub_id, "period_start": paid_at, "period_end": expires_at}
            if first:
                self.grants.give(
                    player.id, plan.id, SOURCES.get(platform, "stars"), starts_at=min(paid_at, now),
                    expires_at=until, meta=meta, grant_id=fresh.grant_id,
                )  # fmt: skip
            elif state != "refunded":
                self.grants.amend(fresh.grant_id, expires_at=until, meta=meta)
                if was == "refunded":
                    self.grants.restore(fresh.grant_id)  # the refund was itself undone
                    conn.execute(
                        "UPDATE payments SET refunded_at = NULL WHERE charge_id = ?", (charge_id,)
                    )
            if state == "ended" and was != "ended":
                self._lock_lost(conn, player.id)
        name, date = plan.name, day_said(expires_at)
        stamp = f"{sub_id}:{state}:{expires_at:.0f}"
        if state == "refunded":
            self.refunded(platform, charge_id, refunded_at)
            return self.subscription(sub_id)
        if first:
            # A charge the books already hold was moved here from another account (a
            # restore onto a new phone): it backed the game once, and earns one number.
            founder = self.enrol_founder(player.id, "payer") if counts and seen is None else None
            self.events.log(
                "purchase.completed", player_id=player.id, product=plan.id, stars=0,
                kind="first", platform=platform, sandbox=not counts,
                founder=founder.number if founder else None, idem=f"paid:{charge_id}",
            )  # fmt: skip
            key = "billing.store_thanks_plan_founder" if founder else "billing.store_thanks_plan"
            self.tell(player.id, key, job_id=f"tell:paid:{charge_id}", name=name, date=date,
                      number=founder.number if founder else 0)  # fmt: skip
            if held_before is not None and held_before.platform != platform:
                # Two plans at once, on two platforms. Neither can be ended from here.
                other = self.catalogue.name(held_before.product)
                self.tell(player.id, "billing.store_double", job_id=f"tell:double:{charge_id}",
                          name=name, other=other)  # fmt: skip
                self._note(player.id, f"They now pay for two plans at once: {name} through the "
                           f"{platform} store and {other} on {held_before.platform}. Neither "
                           "can be stopped from here; they have been told how.",
                           charge=charge_id)  # fmt: skip
            return self.subscription(sub_id)
        if seen is None and longer and state != "ended":
            self.events.log("subscription.renewed", player_id=player.id, product=plan.id,
                            stars=0, platform=platform, idem=f"paid:{charge_id}")  # fmt: skip
            if was in ("ended", "refunded"):
                self.tell(player.id, "billing.store_thanks_plan", job_id=f"tell:paid:{charge_id}",
                          name=name, date=date, number=0)  # fmt: skip
        if state == was:
            return self.subscription(sub_id)
        if state == "cancelled":
            self.events.log("subscription.cancelled", player_id=player.id, product=plan.id,
                            idem=f"sub:{stamp}")  # fmt: skip
            self.tell(player.id, "billing.store_cancelled", job_id=f"tell:{stamp}",
                      name=name, date=date)  # fmt: skip
        elif state == "failed":
            self.events.log("subscription.failed", player_id=player.id, product=plan.id,
                            idem=f"sub:{stamp}")  # fmt: skip
            self.tell(player.id, "billing.store_renewal_failed", job_id=f"tell:{stamp}",
                      name=name, date=day_said(until))  # fmt: skip
        elif state == "active" and was in ("cancelled", "failed"):
            self.tell(player.id, "billing.store_resumed", job_id=f"tell:{stamp}",
                      name=name, date=date)  # fmt: skip
        elif state == "ended":
            self.events.log(
                "subscription.lapsed", player_id=player.id, product=plan.id,
                why="no renewal" if was in RENEWING else "cancelled",
                idem=f"sub:{sub_id}:ended:{expires_at:.0f}",
            )  # fmt: skip
            self.tell(player.id, "billing.store_ended",
                      job_id=f"tell:{sub_id}:ended:{expires_at:.0f}", name=name)  # fmt: skip
        return self.subscription(sub_id)

    def store_once(
        self, platform: str, store_user: str, product: str, store_product: str, *,
        charge_id: str, paid_at: float, usd: float | None = None, counts: bool = True,
        found_by: str = "sync",
    ) -> bool:  # fmt: skip
        """Something bought once through a store. True the first time it is written down."""
        player = self.identities.find_player(platform, store_user)
        item = self.catalogue.product(product)
        if player is None or item is None:
            return False
        worth = round(max(0.0, usd), 4) if (usd is not None and counts) else None
        estimate = round(item.usd * 0.85, 4) if counts else 0.0
        with self.db.tx() as conn:
            # Read inside the transaction that writes: see store_plan.
            seen = self.payment(charge_id)
            if seen is not None:
                if worth is not None and seen.refunded_at is None:
                    conn.execute(
                        "UPDATE payments SET usd_received = ? WHERE charge_id = ?",
                        (worth, charge_id),
                    )
                return False
            self._write_store_payment(
                conn, platform, store_user, player.id, product, store_product, charge_id, "once",
                paid_at, None, worth if worth is not None else estimate,
                found_by if counts else "sandbox",
            )  # fmt: skip
            self._deliver_once(player.id, product, charge_id, paid_at,
                               SOURCES.get(platform, "stars"))  # fmt: skip
        self.events.log(
            "purchase.completed", player_id=player.id, product=product, stars=0, kind="once",
            platform=platform, sandbox=not counts, idem=f"paid:{charge_id}",
        )  # fmt: skip
        self.tell(player.id, f"billing.store_thanks_{product}", job_id=f"tell:paid:{charge_id}",
                  name=item.name)  # fmt: skip
        return True

    def store_plans(self, platform: str, store_user: str) -> list[Subscription]:
        """Every plan the books hold for one buyer at a store."""
        rows = self.db.query(
            "SELECT * FROM subscriptions WHERE platform = ? AND external_user_id = ? "
            "ORDER BY started_at, id",
            (platform, store_user),
        )
        return [_subscription(r) for r in rows]

    def forget(self, player_id: str) -> None:
        """An account is being deleted. Its plans stop renewing, and the records of its
        money, which have to be kept, no longer say which player they were.

        The cost ledger holds only a player's random id. A payment has to hold the
        platform account that paid, to be able to give the money back. Keeping both on one
        row would tie the two together for good, so the random id comes off.
        """
        for plan in self.subscriptions(player_id, live=True):
            self.ask_stop(plan.id)
        with self.db.tx() as conn:
            conn.execute("UPDATE payments SET player_id = NULL WHERE player_id = ?", (player_id,))
            conn.execute(
                "UPDATE subscriptions SET player_id = ? WHERE player_id = ?", (GONE, player_id)
            )
            conn.execute("DELETE FROM orders WHERE player_id = ? AND status = 'open'", (player_id,))
            conn.execute("UPDATE orders SET player_id = ? WHERE player_id = ?", (GONE, player_id))
        self.allowances.forget(player_id)

    # -- time passing ------------------------------------------------------------------------

    def sweep(self) -> dict[str, int]:
        """Remind people whose plan renews soon, and end the plans that have run out."""
        now = self.clock.now()
        done = {"reminded": 0, "ended": 0}
        rows = self.db.query("SELECT * FROM subscriptions WHERE status IN (?, ?, ?)", LIVE)
        for sub in [_subscription(r) for r in rows]:
            name = self.catalogue.name(sub.product)
            if now >= self.access_until(sub):
                with self.db.tx() as conn:
                    conn.execute(
                        "UPDATE subscriptions SET status = 'ended', updated_at = ? WHERE id = ?",
                        (now, sub.id),
                    )
                    self._lock_lost(conn, sub.player_id)
                lapsed = sub.status in RENEWING  # it should have renewed, and did not
                self.events.log(
                    "subscription.lapsed", player_id=sub.player_id, product=sub.product,
                    why="no renewal" if lapsed else "cancelled",
                    idem=f"sub:{sub.id}:ended:{sub.expires_at:.0f}",
                )  # fmt: skip
                change = sub.change_to if sub.change_to and self.catalogue.on_sale_now(
                    sub.change_to) else None  # fmt: skip
                key = "billing.ended_change" if change else "billing.ended"
                self.tell(
                    sub.player_id, "billing.store_ended" if sub.platform in STORES else key,
                    job_id=f"tell:{sub.id}:ended:{sub.expires_at:.0f}", name=name,
                    next=self.catalogue.name(change) if change else "", offer=change or "",
                )  # fmt: skip
                done["ended"] += 1
            elif (
                sub.status == "active"
                and sub.platform not in STORES  # a store sends its own reminders
                and sub.expires_at - REMIND_AHEAD_SECONDS <= now < sub.expires_at
                and sub.reminded_for != sub.expires_at
            ):
                # A renewal fails when the buyer's balance is short. Say so in good time.
                with self.db.tx() as conn:
                    conn.execute(
                        "UPDATE subscriptions SET reminded_for = ? WHERE id = ?",
                        (sub.expires_at, sub.id),
                    )
                self.tell(
                    sub.player_id, "billing.renews_soon",
                    job_id=f"tell:{sub.id}:remind:{sub.expires_at:.0f}", name=name,
                    stars=sub.stars, date=day_said(sub.expires_at),
                )  # fmt: skip
                done["reminded"] += 1
        return done

    def outage_credit(self, days: int, key: str) -> int:
        """After the game was down, every plan gets the days back. ``key`` names the
        outage, so it is made good once. Returns how many plans were credited."""
        if days <= 0 or self.db.kv_get(f"credit:{key}") is not None:
            return 0
        rows = self.db.query("SELECT * FROM subscriptions WHERE status IN (?, ?, ?)", LIVE)
        subs = [_subscription(r) for r in rows]
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                (f"credit:{key}", f"{days}:{self.clock.now():.0f}"),
            )
            for sub in subs:
                conn.execute(
                    "UPDATE subscriptions SET credit_days = credit_days + ?, updated_at = ? "
                    "WHERE id = ?",
                    (int(days), self.clock.now(), sub.id),
                )
        for sub in subs:
            fresh = self.subscription(sub.id)
            assert fresh is not None
            self.grants.amend(sub.grant_id, expires_at=self.access_until(fresh))
        self.events.log("ops.outage_credit", days=int(days), plans=len(subs), outage=key)
        return len(subs)


def outage_days(seconds: float, threshold_hours: float) -> int:
    """How many days an outage owes: none under the threshold, then a day for each day
    or part of a day it lasted."""
    if seconds <= threshold_hours * 3600:
        return 0
    return max(1, math.ceil(seconds / DAY_SECONDS))
