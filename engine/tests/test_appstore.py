"""Purchases made in the iPhone app: the game asks the store's provider, and writes it down."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from paracosm.app import Services, build_services
from paracosm.billing.appstore import (
    APP_KEY_ENV,
    AUTH_ENV,
    HEARD_KEY,
    KEY_ENV,
    REFUSED_KEY,
    SIGNING_ENV,
    STORE_SYNC_JOB,
    AppStore,
    KeyCheck,
    KeyRefused,
    StoreUnreachable,
    moment,
    signed,
)
from paracosm.clock import FakeClock
from paracosm.config import load_config
from paracosm.net import HttpError, HttpUnreachable
from test_api import ALICE, TOKEN, Client, Rig

DAY = 86_400.0
MONTH = 31 * DAY
RESIDENT, WORLDBUILDER = "paracosm.resident.monthly", "paracosm.worldbuilder.monthly"
CHRONICLE = "paracosm.chronicle"
SECRET, SIGNING, AUTH = "sk_test_the_games_own_key", "whsec_for_notices", "Bearer from-the-provider"


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Provider:
    """The purchase provider: what each buyer holds, and the answers it gives when asked.
    Shaped as its own documentation shapes them."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.buyers: dict[str, dict[str, Any]] = {}
        self.asked: list[tuple[str, str]] = []
        self.down = False
        self.charges = 0

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        buyer = url.rsplit("/", 1)[1]
        self.asked.append((method, buyer))
        if self.down:
            raise HttpUnreachable(url)
        if kwargs["headers"]["Authorization"] != f"Bearer {SECRET}":
            raise HttpError(401, "Invalid API key")
        if method == "DELETE":
            self.buyers.pop(buyer, None)
            return 200, {}, {"app_user_id": buyer, "deleted": True}
        held = self.buyers.setdefault(buyer, {"subscriptions": {}, "non_subscriptions": {}})
        subscriber = {**held, "original_app_user_id": buyer,
                      "management_url": "https://apps.apple.com/account"}  # fmt: skip
        return 200, {}, {"subscriber": subscriber}

    def _charge(self) -> str:
        self.charges += 1
        return f"20000009{self.charges:04d}"

    def plan(self, buyer: str, product: str) -> dict[str, Any]:
        entry: dict[str, Any] = self.buyers[buyer]["subscriptions"][product]
        return entry

    def buy(self, buyer: str, product: str, *, sandbox: bool = False, days: float = 31) -> str:
        """A plan begins, or is paid for again: a new charge, paid up to a month from now."""
        now, charge = self.clock.now(), self._charge()
        held = self.buyers.setdefault(buyer, {"subscriptions": {}, "non_subscriptions": {}})
        before = held["subscriptions"].get(product, {})
        held["subscriptions"][product] = {
            "store": "app_store", "is_sandbox": sandbox, "period_type": "normal",
            "ownership_type": "PURCHASED", "store_transaction_id": charge,
            "original_purchase_date": before.get("original_purchase_date") or iso(now),
            "purchase_date": iso(now), "expires_date": iso(now + days * DAY),
            "unsubscribe_detected_at": None, "billing_issues_detected_at": None,
            "grace_period_expires_date": None, "refunded_at": None, "auto_resume_date": None,
        }  # fmt: skip
        return charge

    def once(self, buyer: str, product: str, *, sandbox: bool = False) -> str:
        charge = self._charge()
        held = self.buyers.setdefault(buyer, {"subscriptions": {}, "non_subscriptions": {}})
        held["non_subscriptions"].setdefault(product, []).append(
            {"id": f"rc{charge}", "store_transaction_id": charge, "is_sandbox": sandbox,
             "purchase_date": iso(self.clock.now()), "store": "app_store"}
        )  # fmt: skip
        return charge


class Shop:
    """A game with the app's API, a store behind it, and one player in the app."""

    def __init__(self, svc: Services, tmp_path: Path, clock: FakeClock, **env: str) -> None:
        self.svc, self.clock = svc, clock
        self.rig = Rig(svc, tmp_path)
        self.provider = Provider(clock)
        keys = {KEY_ENV: SECRET, AUTH_ENV: AUTH, SIGNING_ENV: SIGNING, **env}
        self.store = AppStore(svc, http=self.provider, env={k: v for k, v in keys.items() if v})
        self.store.install(self.rig.bench.engine)
        self.rig.bench.engine.appstore = self.store
        svc.switches.set("apple_payments", True)
        self.app = self.rig.client()
        self.app.sign_in()
        self.signed_at = clock.now()
        self.app.turn("start")  # the app's own table exists once they begin
        self.rig.settle()
        self.buyer = self.plans()["store_user"]
        self.player = self.player_of(self.app)
        self.notices = 0

    def player_of(self, app: Client) -> str:
        status, home = app.call("GET", "/v1/home")
        assert status == 200
        session = self.rig.front.sessions.find(app.token)
        assert session is not None
        return session.player_id

    def _still_in(self) -> None:
        """A month may have gone by on the clock: the app signs in again, as it would."""
        if self.clock.now() - self.signed_at > DAY:
            self.app.sign_in()
            self.signed_at = self.clock.now()

    def plans(self, app: Client | None = None) -> dict[str, Any]:
        self._still_in()
        status, body = (app or self.app).call("GET", "/v1/plans")
        assert status == 200, body
        return dict(body)

    def sync(self, app: Client | None = None) -> dict[str, Any]:
        self._still_in()
        status, body = (app or self.app).call("POST", "/v1/store/sync", {})
        assert status == 200, body
        return dict(body)

    def notice(
        self, kind: str, buyer: str | None = None, *, sign: bool = True,
        headers: dict[str, str] | None = None, **fields: Any,
    ) -> tuple[int, Any]:  # fmt: skip
        """Send a notice as the provider does: signed over the body exactly as sent."""
        self.notices += 1
        event = {"id": f"EVT-{self.notices:04d}", "type": kind, "environment": "PRODUCTION",
                 "store": "APP_STORE", "app_user_id": buyer or self.buyer,
                 "original_app_user_id": buyer or self.buyer, "aliases": [buyer or self.buyer],
                 "event_timestamp_ms": int(self.clock.now() * 1000), **fields}  # fmt: skip
        return self.post({"api_version": "1.0", "event": event}, sign=sign, headers=headers)

    def post(
        self, notice: dict[str, Any], *, sign: bool = True,
        headers: dict[str, str] | None = None, at: float | None = None,
    ) -> tuple[int, Any]:  # fmt: skip
        body = json.dumps(notice).encode()
        sent = {"Authorization": AUTH, "Content-Type": "application/json"}
        if sign:
            moment_signed = self.clock.now() if at is None else at
            sent["X-RevenueCat-Webhook-Signature"] = signed(SIGNING, body, moment_signed)
        sent.update(headers or {})
        import urllib.error
        import urllib.request

        request = urllib.request.Request(  # noqa: S310
            f"http://127.0.0.1:{self.rig.api.port}/v1/store/notice",
            data=body,
            method="POST",
            headers=sent,
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310
                return answer.status, json.loads(answer.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def work(self) -> None:
        """Let every job that is due run, and every table finish what it was told."""
        for _ in range(4):
            self.rig.settle()

    def standing(self, player_id: str | None = None) -> str:
        player = self.svc.identities.get_player(player_id or self.player)
        held = self.svc.entitlements.standing(player).plan
        return held.name if held else "Visitor"

    def said(self, app: Client | None = None) -> list[str]:
        self._still_in()
        return [turn["reply"]["text"] for turn in (app or self.app).feed(after=0)
                if turn.get("reply")]  # fmt: skip

    def payments(self) -> list[Any]:
        return self.svc.sales.payments()

    def plan_row(self, product: str = WORLDBUILDER, buyer: str | None = None) -> Any:
        return self.svc.sales.subscription_by_payload("apple", buyer or self.buyer, product)


@pytest.fixture
def svc(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Services]:
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "paracosm.toml"
    path.write_text(
        '[access]\nmode = "open"\n[api]\nsite = "https://play.example"\npages = ""\n'
        '[apple]\nsdk_key = "appl_the_public_key"\n'
    )
    services = build_services(load_config(path, home=home), clock)
    services.switches.set("app_devices", True)
    yield services
    services.close()


@pytest.fixture
def shop(svc: Services, tmp_path: Path, clock: FakeClock) -> Iterator[Shop]:
    made = Shop(svc, tmp_path, clock)
    yield made
    made.rig.api.stop()


# -- the Plans screen ----------------------------------------------------------------------------


def test_the_plans_screen_is_told_what_there_is_and_the_name_to_buy_under(shop: Shop) -> None:
    told = shop.plans()
    assert told["selling"] and told["may_buy_plan"] and told["sandbox"]
    # A name made up for buying and nothing else: a random UUID, which is the shape the
    # provider can pass on to Apple with each purchase.
    import uuid

    assert uuid.UUID(told["store_user"]).version == 4 and told["store_user"] != shop.player
    assert shop.plans()["store_user"] == told["store_user"]  # the same name every time
    assert [(p["key"], p["apple"], p["usd"]) for p in told["plans"]] == [
        ("resident", RESIDENT, 4.99), ("worldbuilder", WORLDBUILDER, 14.99),
    ]  # fmt: skip
    assert "800 turns" in told["plans"][0]["blurb"]
    assert told["extras"] == []  # nothing is sold one at a time until the maker says so
    assert told["held"] is None and "Visitor" in told["lines"][0]
    assert "renews every month through your Apple ID" in told["words"]
    assert told["manage"] == "https://apps.apple.com/account/subscriptions"
    assert told["sdk_key"] == "appl_the_public_key"  # public: every copy of the app is handed it
    # Asked for its plans card, the game sends the app to that screen instead of selling there.
    made = shop.app.turn("command", name="plans")["reply"]
    assert made["open"] == "plans" and made["choices"] == []
    assert "Plans have a screen of their own here" in made["text"]


def test_a_plan_the_maker_is_trying_shows_in_the_app_as_it_does_in_a_chat(shop: Shop) -> None:
    """One account has one standing, and the app is told it by the same rules as a chat:
    whoever opens the app as the maker's account sees the plan being tried."""
    rules = shop.svc.entitlements
    rules.play_as(shop.player, "architect")
    told = shop.plans()
    assert (told["held"]["plan"], told["held"]["source"]) == ("architect", "test")
    assert [line for line in told["lines"] if line.startswith("This is a test the maker set")] == [
        "This is a test the maker set: Architect exactly, with nothing on top, until "
        f"{told['held']['date']}."
    ]
    assert shop.app.call("GET", "/v1/home")[1]["player"]["plan"] == "Architect"
    rules.play_as(shop.player, "")
    told = shop.plans()
    assert told["held"] is None and not [line for line in told["lines"] if "a test" in line]
    assert shop.app.call("GET", "/v1/home")[1]["player"]["plan"] == "Visitor"


def test_nothing_is_sold_in_the_app_until_its_own_switch_and_key_say_so(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    shop = Shop(svc, tmp_path, clock)
    try:
        svc.switches.set("apple_payments", False)
        closed = shop.plans()
        assert not closed["selling"] and closed["plans"] == [] and closed["store_user"] == ""
        assert closed["sdk_key"] == ""
        assert closed["words"] == "Plans are not on sale in the app yet."
        svc.switches.set("apple_payments", True)
        svc.switches.set("sales_stopped", True)
        assert not shop.plans()["selling"]
        svc.switches.set("sales_stopped", False)
        svc.switches.set("payments_enabled", False)  # Telegram's switch is not this one
        assert shop.plans()["selling"]
        shop.store.env = {}  # no key for the provider: there is nobody to ask
        assert not shop.plans()["selling"]
        # In the app, the game's own plans card points at that screen and sells nothing.
        made = shop.app.turn("command", name="plans")
        assert "Paid plans are not open yet." in made["reply"]["text"]
    finally:
        shop.rig.api.stop()


# -- a plan, from its first charge to its end ------------------------------------------------------


def test_a_first_purchase_is_asked_about_written_down_and_thanked(shop: Shop) -> None:
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    told = shop.sync()
    assert told["found"] == {"plans": 1, "once": 0, "ended": 0}
    assert told["held"]["name"] == "Worldbuilder" and told["held"]["platform"] == "apple"
    assert told["held"]["state"] == "active" and told["held"]["source"] == "apple"
    assert shop.standing() == "Worldbuilder"
    (payment,) = shop.payments()
    assert payment.charge_id == f"apple:{charge}" and payment.platform == "apple"
    assert (payment.kind, payment.stars, payment.found_by) == ("first", 0, "sync")
    assert payment.usd_received == round(14.99 * 0.85, 4)  # an estimate, until a notice says
    assert payment.external_user_id == shop.buyer and payment.player_id == shop.player
    row = shop.plan_row()
    assert row.status == "active" and row.expires_at == pytest.approx(shop.clock.now() + MONTH)
    grant = shop.svc.grants.get(row.grant_id)
    assert grant is not None and grant.source == "apple"
    assert grant.expires_at == pytest.approx(row.expires_at + 2 * DAY)  # the game's own grace
    founder = shop.svc.sales.founder(shop.player)
    assert founder is not None and founder.number == 1  # the first to pay, on any platform
    shop.work()
    thanks = [line for line in shop.said() if line.startswith("Thank you.")]
    assert thanks == [
        "Thank you. You are a Worldbuilder now, and Founder No. 1: one of the first to back "
        f"this game. Paid up to {told['held']['date']}. It renews then through the App Store "
        "unless you stop it there."
    ]
    # Asked again, nothing is written twice and nobody is thanked twice.
    assert shop.sync()["found"] == {"plans": 1, "once": 0, "ended": 0}
    shop.work()
    assert len(shop.payments()) == 1 and len([s for s in shop.said() if "Thank you" in s]) == 1


def test_a_renewal_is_heard_of_and_then_asked_about(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    first_end = shop.plan_row().expires_at
    shop.clock.advance(30 * DAY)
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    status, heard = shop.notice(
        "RENEWAL", transaction_id=charge, product_id=WORLDBUILDER, price=14.99,
        commission_percentage=0.3, tax_percentage=0.05,
    )  # fmt: skip
    assert (status, heard) == (200, {"ok": True, "heard": "queued"})
    assert len(shop.payments()) == 1  # hearing writes nothing down about money: asking does
    shop.work()
    first, renewal = shop.payments()
    assert renewal.charge_id == f"apple:{charge}" and renewal.kind == "renewal"
    assert renewal.found_by == "notice"
    # What it brought in is the notice's own figure: the price, less the store's share and tax.
    assert renewal.usd_received == round(14.99 * (1 - 0.3 - 0.05), 4)
    row = shop.plan_row()
    assert row.status == "active" and row.expires_at > first_end
    assert row.first_charge_id == first.charge_id and row.last_charge_id == renewal.charge_id
    # Nobody is reminded to top up a balance: the store charges a card, and says so itself.
    shop.clock.advance(29 * DAY)
    assert shop.svc.sales.sweep() == {"reminded": 0, "ended": 0}
    shop.clock.advance(-29 * DAY)
    grant = shop.svc.grants.get(row.grant_id)
    assert grant is not None and grant.meta["period_start"] == pytest.approx(shop.clock.now())
    # The same notice again is known by its own id, and does nothing.
    again = {"api_version": "1.0", "event": {"id": "EVT-0001", "type": "RENEWAL",
                                             "app_user_id": shop.buyer}}  # fmt: skip
    assert shop.post(again) == (200, {"ok": True, "heard": "seen"})
    shop.work()
    assert len(shop.payments()) == 2


def test_stopping_a_plan_lets_it_run_out_and_then_it_ends(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.work()
    shop.clock.advance(3 * DAY)
    shop.provider.plan(shop.buyer, WORLDBUILDER)["unsubscribe_detected_at"] = iso(shop.clock.now())
    assert shop.notice("CANCELLATION", cancel_reason="UNSUBSCRIBE")[0] == 200
    shop.work()
    row = shop.plan_row()
    assert row.status == "cancelled"
    grant = shop.svc.grants.get(row.grant_id)
    assert grant is not None and grant.expires_at == pytest.approx(row.expires_at)  # no grace
    assert shop.standing() == "Worldbuilder"  # paid for, so kept to the end of what was paid
    assert any(s.startswith("Renewal of Worldbuilder is off. It runs to") for s in shop.said())
    # They change their mind before it ends.
    shop.provider.plan(shop.buyer, WORLDBUILDER)["unsubscribe_detected_at"] = None
    shop.notice("UNCANCELLATION")
    shop.work()
    assert shop.plan_row().status == "active"
    assert any(s.startswith("Worldbuilder will renew again on") for s in shop.said())
    # And stop it again, and this time let it run out.
    shop.provider.plan(shop.buyer, WORLDBUILDER)["unsubscribe_detected_at"] = iso(shop.clock.now())
    shop.notice("CANCELLATION", cancel_reason="UNSUBSCRIBE")
    shop.work()
    shop.clock.advance(29 * DAY)
    assert shop.standing() == "Visitor"  # its time is up, whether or not anyone has said so
    shop.notice("EXPIRATION", expiration_reason="UNSUBSCRIBE")
    shop.work()
    assert shop.plan_row().status == "ended"
    assert shop.said()[-1].startswith("Worldbuilder has ended. Your stories are saved")
    assert shop.plans()["held"] is None
    assert shop.svc.sales.sweep() == {"reminded": 0, "ended": 0}


def test_a_charge_that_fails_keeps_the_plan_while_the_store_tries_again(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.clock.advance(31 * DAY + 60)  # the month is up, and the card was declined
    entry = shop.provider.plan(shop.buyer, WORLDBUILDER)
    entry["billing_issues_detected_at"] = iso(shop.clock.now())
    entry["grace_period_expires_date"] = iso(shop.clock.now() + 16 * DAY)
    shop.notice("BILLING_ISSUE", grace_period_expiration_at_ms=1)
    shop.work()
    row = shop.plan_row()
    assert row.status == "failed"
    grant = shop.svc.grants.get(row.grant_id)
    # The store's own grace is longer than the game's two days, and is the one that holds.
    assert grant is not None and grant.expires_at == pytest.approx(shop.clock.now() + 16 * DAY)
    assert any("could not renew: the App Store could not take the payment" in s
               for s in shop.said())  # fmt: skip
    shop.clock.advance(10 * DAY)
    assert shop.standing() == "Worldbuilder"
    # The buyer puts their card right, and the store's next try goes through.
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.notice("RENEWAL", transaction_id=charge, price=14.99, commission_percentage=0.15)
    shop.work()
    row = shop.plan_row()
    assert row.status == "active" and row.last_charge_id == f"apple:{charge}"
    assert [p.kind for p in shop.payments()] == ["first", "renewal"]
    assert any(s.startswith("Worldbuilder will renew again on") for s in shop.said())


def test_without_the_stores_grace_a_failed_plan_ends_after_the_games_own(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, RESIDENT)
    shop.sync()
    shop.clock.advance(30 * DAY)
    shop.provider.plan(shop.buyer, RESIDENT)["billing_issues_detected_at"] = iso(shop.clock.now())
    shop.notice("BILLING_ISSUE")
    shop.work()
    assert shop.plan_row(RESIDENT).status == "failed" and shop.standing() == "Resident"
    shop.clock.advance(1.5 * DAY)  # past what was paid for: the store now says it has ended
    assert shop.store.due() == 1
    shop.work()
    assert shop.plan_row(RESIDENT).status == "ended" and shop.standing() == "Visitor"
    assert shop.store.due() == 0  # nothing left to ask about


def test_a_refund_from_the_store_ends_the_plan_at_once(shop: Shop) -> None:
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.clock.advance(2 * DAY)
    entry = shop.provider.plan(shop.buyer, WORLDBUILDER)
    entry["refunded_at"] = entry["expires_date"] = iso(shop.clock.now())
    shop.notice("CANCELLATION", cancel_reason="CUSTOMER_SUPPORT", transaction_id=charge,
                price=-14.99)  # fmt: skip
    shop.work()
    (payment,) = shop.payments()
    assert payment.refunded_at == pytest.approx(shop.clock.now())
    assert shop.svc.sales.receipts_usd(0.0) == 0.0
    row = shop.plan_row()
    grant = shop.svc.grants.get(row.grant_id)
    assert row.status == "refunded" and grant is not None and grant.revoked_at is not None
    assert shop.standing() == "Visitor"
    assert shop.said()[-1] == "The App Store has refunded Worldbuilder, and it has ended."
    assert shop.svc.flags.get(shop.player, "refunds") == "1"
    # Heard of again, it is not taken back twice.
    shop.notice("CANCELLATION", cancel_reason="CUSTOMER_SUPPORT", transaction_id=charge)
    shop.work()
    assert shop.svc.flags.get(shop.player, "refunds") == "1"
    assert len([s for s in shop.said() if "refunded" in s]) == 1


def test_moving_up_is_at_once_and_moving_down_is_when_the_month_ends(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, RESIDENT)
    shop.sync()
    assert shop.standing() == "Resident"
    # Up: the store ends the smaller plan now and starts the bigger one.
    shop.clock.advance(5 * DAY)
    shop.provider.plan(shop.buyer, RESIDENT)["expires_date"] = iso(shop.clock.now())
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.notice("PRODUCT_CHANGE", new_product_id=WORLDBUILDER)
    shop.notice("INITIAL_PURCHASE", transaction_id=charge, product_id=WORLDBUILDER, price=14.99)
    shop.work()
    assert shop.standing() == "Worldbuilder"
    assert shop.plan_row(RESIDENT).status == "ended" and shop.plan_row().status == "active"
    assert shop.plans()["held"]["name"] == "Worldbuilder"
    # Down: the bigger plan runs its month out, and the smaller begins when it ends.
    shop.clock.advance(31 * DAY + 60)
    shop.provider.buy(shop.buyer, RESIDENT)
    assert shop.store.due() == 1  # no notice came: the game asks because the month is up
    shop.work()
    assert shop.plan_row().status == "ended" and shop.plan_row(RESIDENT).status == "active"
    assert shop.standing() == "Resident"
    assert [p.kind for p in shop.payments()] == ["first", "first", "renewal"]


def test_a_renewal_whose_notice_never_comes_is_found_before_the_plan_is_ended(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.clock.advance(30 * DAY)
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)  # the store renews it, and says nothing
    shop.clock.advance(1 * DAY + 60)  # what the game knows was paid for is now over
    assert shop.standing() == "Worldbuilder"  # the game's grace: a renewal may be on its way
    assert shop.svc.sales.sweep() == {"reminded": 0, "ended": 0}
    assert shop.store.due() == 1 and shop.store.due() == 1  # asked for once, however often
    shop.work()
    row = shop.plan_row()
    assert row.status == "active" and row.last_charge_id == f"apple:{charge}"
    assert shop.payments()[-1].found_by == "sweep"
    assert shop.store.due() == 0
    assert len([job for job in shop.svc.db.query("SELECT id FROM jobs WHERE kind = ?",
                                                 (STORE_SYNC_JOB,))]) == 1  # fmt: skip


def test_an_old_notice_that_arrives_late_changes_nothing(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.work()
    # A cancellation from before they changed their mind, delivered after: the game does
    # not take the notice's word for anything. It asks, and the store says the plan renews.
    assert shop.notice("CANCELLATION", cancel_reason="UNSUBSCRIBE")[0] == 200
    shop.notice("EXPIRATION", expiration_reason="UNSUBSCRIBE")
    shop.work()
    assert shop.plan_row().status == "active" and shop.standing() == "Worldbuilder"
    assert not any("Renewal of" in s or "has ended" in s for s in shop.said())


# -- bought once ---------------------------------------------------------------------------------


def test_something_bought_once_is_given_once_and_taken_back_if_refunded(shop: Shop) -> None:
    charge = shop.provider.once(shop.buyer, CHRONICLE)
    assert shop.sync()["found"] == {"plans": 0, "once": 1, "ended": 0}
    assert shop.svc.allowances.unused(shop.player, "chronicle") == 1
    (payment,) = shop.payments()
    assert (payment.charge_id, payment.kind, payment.product) == (
        f"apple:{charge}", "once", "chronicle",
    )  # fmt: skip
    assert payment.usd_received == round(1.99 * 0.85, 4)
    shop.work()
    assert shop.said()[-1] == (
        "Thank you for Illustrated chronicle. It is yours to use on any finished story."
    )
    assert shop.sync()["found"]["once"] == 0  # asked again: it is the same purchase
    second = shop.provider.once(shop.buyer, CHRONICLE)
    shop.notice("NON_RENEWING_PURCHASE", transaction_id=second, product_id=CHRONICLE, price=1.99,
                commission_percentage=0.15, tax_percentage=0.0)  # fmt: skip
    shop.work()
    assert shop.svc.allowances.unused(shop.player, "chronicle") == 2
    # The store gives the first one back. Only a notice says so.
    shop.notice("CANCELLATION", cancel_reason="CUSTOMER_SUPPORT", transaction_id=charge,
                product_id=CHRONICLE)  # fmt: skip
    shop.work()
    assert shop.svc.allowances.unused(shop.player, "chronicle") == 1
    assert shop.svc.sales.payment(f"apple:{charge}").refunded_at is not None  # type: ignore[union-attr]
    assert shop.svc.sales.payment(f"apple:{second}").refunded_at is None  # type: ignore[union-attr]
    # A refund of something the game never saw is put before the maker, and takes nothing.
    shop.notice("CANCELLATION", cancel_reason="CUSTOMER_SUPPORT", transaction_id="999")
    shop.work()
    (item,) = [i for i in shop.svc.desk.items(status="open") if i.kind == "payment"]
    assert "refunded a purchase the game has no record of" in item.text
    assert shop.svc.allowances.unused(shop.player, "chronicle") == 1


# -- who a notice is believed from ---------------------------------------------------------------


def test_a_notice_is_heard_only_if_it_proves_where_it_came_from(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    event = {"api_version": "1.0", "event": {"id": "EVT-forged", "type": "INITIAL_PURCHASE",
                                             "app_user_id": shop.buyer}}  # fmt: skip
    assert shop.post(event, sign=False)[0] == 401  # not signed
    assert shop.post(event, headers={"Authorization": "Bearer guessed"})[0] == 401
    assert shop.post(event, headers={"X-RevenueCat-Webhook-Signature": "t=1,v1=00"})[0] == 401
    stale = shop.post(event, at=shop.clock.now() - 301)  # signed more than five minutes ago
    assert stale == (401, {"error": "not_heard", "message": "signed too long ago"})
    wrong_body = signed(SIGNING, b'{"something": "else"}', shop.clock.now())
    assert shop.post(event, headers={"X-RevenueCat-Webhook-Signature": wrong_body})[0] == 401
    shop.work()
    assert shop.payments() == [] and shop.standing() == "Visitor"
    assert shop.svc.db.scalar("SELECT COUNT(*) FROM store_notices") == 0
    # Signed as the provider signs, it is heard.
    assert shop.post(event) == (200, {"ok": True, "heard": "queued"})
    shop.work()
    assert shop.standing() == "Worldbuilder"
    # The provider's own test notice is answered and does nothing.
    test = {"api_version": "1.0", "event": {"id": "EVT-test", "type": "TEST"}}
    assert shop.post(test) == (200, {"ok": True, "heard": "test"})
    # A notice about a buyer who is not here is taken and forgotten.
    assert shop.notice("RENEWAL", buyer="su_somebody_else")[1]["heard"] == "nobody"
    assert shop.post({"api_version": "1.0"})[0] == 400
    assert shop.post({"api_version": "1.0", "event": {"type": "RENEWAL"}})[0] == 400


def test_with_no_way_to_prove_a_notice_none_is_listened_to(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    shop = Shop(svc, tmp_path, clock, **{AUTH_ENV: "", SIGNING_ENV: ""})
    try:
        assert not shop.store.listening
        assert shop.notice("RENEWAL", sign=False)[0] == 404
        # With only one of the two set, that one is enough, and it must hold.
        shop.store.env = {KEY_ENV: SECRET, AUTH_ENV: AUTH}
        assert shop.notice("RENEWAL", sign=False)[0] == 200
        assert shop.notice("RENEWAL", sign=False, headers={"Authorization": "no"})[0] == 401
        shop.store.env = {KEY_ENV: SECRET, SIGNING_ENV: SIGNING}
        assert shop.notice("RENEWAL", headers={"Authorization": "anything"})[0] == 200
        assert shop.notice("RENEWAL", sign=False)[0] == 401
    finally:
        shop.rig.api.stop()


# -- the sandbox, a store that is down, and two phones ---------------------------------------------


def test_a_test_purchase_gives_what_a_real_one_would_and_is_worth_nothing(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    """Apple's reviewers buy in the sandbox on the build that goes on sale. If that gave
    nothing, the app would be sent back. So it counts, unless the maker says otherwise."""
    shop = Shop(svc, tmp_path, clock)
    try:
        assert shop.store.accept_sandbox  # as the game ships
        # A maker whose test build has got out can say that test purchases count for nothing.
        shop.store.accept_sandbox = False
        shop.provider.buy(shop.buyer, WORLDBUILDER, sandbox=True)
        shop.provider.once(shop.buyer, CHRONICLE, sandbox=True)
        assert shop.sync()["found"] == {"plans": 0, "once": 0, "ended": 0}
        assert shop.payments() == [] and shop.standing() == "Visitor"
        # As it ships: a tester's, or a reviewer's, test purchase gives what it would.
        shop.store.accept_sandbox = True
        told = shop.sync()
        assert told["sandbox"] and told["found"] == {"plans": 1, "once": 1, "ended": 0}
        assert shop.standing() == "Worldbuilder"
        assert {p.found_by for p in shop.payments()} == {"sandbox"}
        assert shop.svc.sales.receipts_usd(0.0) == 0.0  # worth nothing, and booked as nothing
        assert shop.svc.sales.founder(shop.player) is None  # and it earns no Founder number
        # Switched off again, what a test purchase gave ends at the next ask.
        shop.store.accept_sandbox = False
        assert shop.sync()["found"] == {"plans": 0, "once": 0, "ended": 1}
        assert shop.standing() == "Visitor" and shop.plan_row().status == "ended"
    finally:
        shop.rig.api.stop()


def test_when_the_store_cannot_be_reached_nothing_is_lost(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.provider.down = True
    status, body = shop.app.call("POST", "/v1/store/sync", {})
    assert status == 503 and body["error"] == "store_unreachable"
    assert "Your purchase is safe" in body["message"]
    with pytest.raises(StoreUnreachable):
        shop.store.reconcile(shop.buyer)
    assert shop.payments() == [] and shop.standing() == "Visitor"
    # A notice is still taken while the store is down: asking is retried, not the notice.
    assert shop.notice("INITIAL_PURCHASE")[0] == 200
    shop.work()
    assert shop.standing() == "Visitor"
    shop.provider.down = False
    shop.clock.advance(120)
    shop.work()
    assert shop.standing() == "Worldbuilder" and len(shop.payments()) == 1


def test_restoring_on_a_new_phone_moves_the_plan_and_pays_for_it_once(shop: Shop) -> None:
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    # A new install: a new account here, and a new name at the store.
    phone = shop.rig.client()
    phone.sign_in()
    phone.turn("start")
    shop.rig.settle()
    other = shop.plans(phone)["store_user"]
    newcomer = shop.player_of(phone)
    assert other != shop.buyer and newcomer != shop.player
    # "Restore purchases" there: the store moves the plan to the new name, and says so.
    shop.provider.buyers[other] = shop.provider.buyers.pop(shop.buyer)
    shop.notice("TRANSFER", buyer=other, transferred_from=[shop.buyer], transferred_to=[other])
    shop.work()
    assert shop.standing(newcomer) == "Worldbuilder" and shop.standing() == "Visitor"
    assert shop.plan_row().status == "ended" and shop.plan_row(buyer=other).status == "active"
    (payment,) = shop.payments()  # one charge, paid once, whoever holds what it bought
    assert payment.charge_id == f"apple:{charge}"
    assert shop.svc.sales.founder(newcomer) is None  # one Founder number for one payment
    assert shop.plans(phone)["held"]["name"] == "Worldbuilder"


# -- two platforms, one account --------------------------------------------------------------------


def test_a_plan_bought_in_the_app_follows_the_account_to_telegram_and_is_managed_at_the_store(
    shop: Shop,
) -> None:
    svc, bench = shop.svc, shop.rig.bench
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    # The player joins their app account to their Telegram one.
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/link")
    code = bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0]
    assert shop.app.call("POST", "/v1/link", {"code": code})[0] == 200
    alice = svc.identities.find_player("telegram", ALICE)
    assert alice is not None and shop.standing(alice.id) == "Worldbuilder"
    assert svc.identities.find_player("apple", shop.buyer).id == alice.id  # type: ignore[union-attr]
    # In Telegram the card says where the plan lives, and offers nothing that would
    # leave them paying twice.
    svc.switches.set("payments_enabled", True)
    bench.say(ALICE, ALICE, "/plans")
    card = bench.last(ALICE)
    assert "Your plan: Worldbuilder." in card.text
    assert "through the App Store, unless you stop it there." in card.text
    assert "Settings on your iPhone, your name, Subscriptions." in card.text
    assert card.buttons() == []
    # Even a checkout opened some other way is refused before anything is charged.
    resident = svc.sales.open_order(alice.id, "plan:resident", "telegram")
    answer = svc.sales.check("telegram", ALICE, resident.payload, resident.stars)
    assert not answer.ok and answer.key == "billing.have_elsewhere"
    # A renewal is still found under the name the app bought with.
    shop.clock.advance(30 * DAY)
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.notice("RENEWAL", transaction_id=charge, price=14.99)
    shop.work()
    assert svc.sales.payment(f"apple:{charge}").player_id == alice.id  # type: ignore[union-attr]
    # Told in their Telegram chat, now that they have one.
    assert shop.plans()["store_user"] == shop.buyer  # and the app keeps buying under it


def test_a_plan_held_through_telegram_is_not_sold_a_second_time_in_the_app(shop: Shop) -> None:
    svc, bench = shop.svc, shop.rig.bench
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/link")
    code = bench.last(ALICE).text.split("Your code is ", 1)[1].split(".", 1)[0]
    assert shop.app.call("POST", "/v1/link", {"code": code})[0] == 200
    alice = svc.identities.find_player("telegram", ALICE)
    assert alice is not None
    svc.switches.set("payments_enabled", True)
    order = svc.sales.open_order(alice.id, "plan:resident", "telegram")
    svc.sales.paid("telegram", ALICE, "tg-charge-1", order.payload, order.stars)
    told = shop.plans()
    assert told["selling"] and not told["may_buy_plan"]
    assert told["held"]["platform"] == "telegram" and told["held"]["name"] == "Resident"
    assert told["words"] == (
        "You have Resident through Telegram. It is changed or stopped there: send /plans "
        "to the bot."
    )
    # They buy one in the app all the same (an old screen, a second phone). The store has
    # already taken the money: it is written down, both are told of, and the maker too.
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    shop.work()
    assert shop.standing(alice.id) == "Worldbuilder"
    texts = [m.text for m in bench.tg.bot_messages(ALICE)]
    assert any(t.startswith("You now have two plans: Worldbuilder from the iPhone app, and "
                            "Resident from Telegram.") for t in texts)  # fmt: skip
    notes = [i.text for i in svc.desk.items(status="open") if i.kind == "payment"]
    assert any("two plans at once" in text for text in notes)


def test_deleting_an_account_asks_the_provider_to_forget_the_buyer_too(shop: Shop) -> None:
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    made = shop.app.turn("command", name="deletemydata")
    shop.app.tap(made["reply"], label="delete")
    shop.work()
    assert ("DELETE", shop.buyer) in shop.provider.asked
    assert shop.buyer not in shop.provider.buyers
    assert shop.svc.identities.find_player("apple", shop.buyer) is None
    (payment,) = shop.payments()
    assert payment.player_id is None  # the money record is kept, and names nobody


def test_dates_the_provider_writes_are_read_and_anything_else_is_not() -> None:
    assert moment("2027-01-12T10:00:00Z") == 1_799_748_000.0
    assert moment("2027-01-12T10:00:00+00:00") == 1_799_748_000.0
    assert moment("2027-01-12T10:00:00") == 1_799_748_000.0
    for wrong in (None, "", "soon", 12, "2027-13-45"):
        assert moment(wrong) is None


def test_the_checker_says_whether_the_game_can_ask_and_whether_it_is_told(svc: Services) -> None:
    from paracosm.admin import doctor as doctoring
    from paracosm.game.demo import demo_library

    def line(env: dict[str, str]) -> tuple[str, str]:
        checks = doctoring.Doctor(svc, demo_library(), env=env).run()
        found = next(c for c in checks if c.name == "app purchases")
        return found.status, found.detail

    assert line({}) == ("PASS", "nothing is sold in the app (apple_payments is off)")
    svc.switches.set("apple_payments", True)
    status, words = line({})
    assert status == "WARN" and "REVENUECAT_SECRET_KEY is not set" in words
    status, words = line({KEY_ENV: SECRET})
    assert status == "WARN" and "notices from the purchase provider are not listened to" in words
    assert line({KEY_ENV: SECRET, SIGNING_ENV: SIGNING}) == (
        "PASS", "the game can ask and is told: on sale",
    )  # fmt: skip
    svc.switches.set("apple_payments", False)
    status, words = line({KEY_ENV: SECRET, AUTH_ENV: AUTH})
    assert status == "PASS" and words.endswith("not on sale (apple_payments is off)")


# -- `paracosm purchases`: the keys tried and written down, and where things stand ----------------

PUBLIC = "appl_the_apps_own_key"
NEWER = "sk_a_key_of_the_second_version"


class Door:
    """The provider's front door, by its own account of its keys: a secret key may delete a
    customer and a public one may not; asking after a customer nobody has heard of makes
    one; and a key of one API version is not known to the other."""

    def __init__(self) -> None:
        self.secret, self.public, self.newer = {SECRET}, {PUBLIC}, {NEWER}
        self.buyers: set[str] = set()
        self.calls: list[tuple[str, str, str]] = []
        self.down = False

    def __call__(self, method: str, url: str, **kwargs: Any) -> tuple[int, dict[str, str], Any]:
        key = kwargs["headers"]["Authorization"].removeprefix("Bearer ")
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        self.calls.append((method, path.rsplit("/", 1)[0], key))
        if self.down:
            raise HttpUnreachable(url)
        if path == "/v2/projects":
            if key in self.newer:
                return 200, {}, {"object": "list", "items": []}
            raise HttpError(401, "Invalid API key")
        if key not in self.secret | self.public:
            raise HttpError(401, "Invalid API key")
        buyer = path.rsplit("/", 1)[1]
        if method == "DELETE":
            if key not in self.secret:
                raise HttpError(403, "Secret API keys should be used for this")
            self.buyers.discard(buyer)
            return 200, {}, {"app_user_id": buyer, "deleted": True}
        new = buyer not in self.buyers
        self.buyers.add(buyer)
        return (201 if new else 200), {}, {"subscriber": {"subscriptions": {}}}


class Asked:
    """The person at the terminal, with their answers ready."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def secret(self, prompt: str) -> str:
        return self.ask(prompt)

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        assert self.answers, f"asked more than was expected: {prompt}"
        return self.answers.pop(0)


class Desk:
    """`paracosm purchases` run at a terminal, with the provider and the person stood in."""

    def __init__(
        self, svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:  # fmt: skip
        from paracosm.admin import cli, setup

        self.svc, self.cli, self.capsys, self.monkeypatch = svc, cli, capsys, monkeypatch
        self.door = Door()
        self.keys = tmp_path / "keys.env"
        self.keys.write_text("PARACOSM_BOT_TOKEN=kept-as-it-was\n")
        self.person = Asked()
        monkeypatch.setattr(cli, "KeyCheck", lambda **kw: KeyCheck(http=self.door, **kw))
        monkeypatch.setattr(setup, "Console", lambda: self.person)
        monkeypatch.setenv("PARACOSM_KEYS_FILE", str(self.keys))
        for name in (KEY_ENV, AUTH_ENV, SIGNING_ENV, APP_KEY_ENV):
            monkeypatch.delenv(name, raising=False)

    def run(self, action: str = "status", *answers: str, again: bool = False) -> tuple[int, str]:
        self.person = Asked(*answers)
        code = self.cli.cmd_purchases(argparse.Namespace(action=action, again=again), self.svc)
        said = self.capsys.readouterr()
        return code, said.out + said.err

    def saved(self) -> dict[str, str]:
        from paracosm.admin.setup import read_env

        return read_env(self.keys)

    def restart(self) -> None:
        """The game is started again, and reads its keys file as it does at every start."""
        for name, value in self.saved().items():
            self.monkeypatch.setenv(name, value)


@pytest.fixture
def desk(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Iterator[Desk]:  # fmt: skip
    """A game that has an address of its own and has never heard of the provider."""
    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "fresh.toml"
    path.write_text('[access]\nmode = "open"\n[api]\nsite = "https://play.example"\n')
    fresh = build_services(load_config(path, home=home), clock)
    yield Desk(fresh, tmp_path, monkeypatch, capsys)
    fresh.close()


def test_setting_up_tries_both_keys_writes_them_down_and_sells_nothing(desk: Desk) -> None:
    code, said = desk.run()
    assert code == 0 and "not set up" in said and "paracosm purchases on" in said
    code, said = desk.run("on", SECRET, PUBLIC)
    assert code == 0, said
    saved = desk.saved()
    assert saved[KEY_ENV] == SECRET and saved[APP_KEY_ENV] == PUBLIC
    assert saved["PARACOSM_BOT_TOKEN"] == "kept-as-it-was"  # what was there is still there
    # The value the provider must send was made here, and is shown with where to paste it.
    value = saved[AUTH_ENV]
    assert len(value) >= 40 and value.replace("-", "").replace("_", "").isalnum()
    assert f"Authorization header:  {value}" in said
    assert "Webhook URL:           https://play.example/v1/store/notice" in said
    assert "choose version V1" in said and "SDK API keys" in said
    # Neither key is ever printed, and the secret one was asked for hidden.
    assert SECRET not in said and "hidden" in desk.person.prompts[0]
    # Every buyer made up for the trying is gone again.
    assert desk.door.buyers == set()
    assert {(m, k) for m, _, k in desk.door.calls} == {
        ("GET", SECRET), ("DELETE", SECRET), ("GET", PUBLIC), ("DELETE", PUBLIC),
    }  # fmt: skip
    # Setting up starts no selling: that switch is the maker's own.
    assert not desk.svc.switches.get("apple_payments")
    assert "Nothing is on sale yet" in said and "paracosm switch apple_payments on" in said


def test_running_it_again_asks_nothing_and_shows_the_same_value(desk: Desk) -> None:
    assert desk.run("on", SECRET, PUBLIC)[0] == 0
    value = desk.saved()[AUTH_ENV]
    before = desk.keys.read_text()
    desk.restart()
    code, said = desk.run("on")  # no answers ready: a question would fail the test
    assert code == 0 and "already holds one" in said
    assert f"Authorization header:  {value}" in said and desk.keys.read_text() == before
    # `--again` asks for both anew, and still keeps the value the provider was given.
    desk.door.public.add("appl_another")
    code, said = desk.run("on", SECRET, "appl_another", again=True)
    assert code == 0 and desk.saved()[APP_KEY_ENV] == "appl_another"
    assert desk.saved()[AUTH_ENV] == value


@pytest.mark.parametrize(
    ("first", "second", "words"),
    [
        (NEWER, None, "that is a V2 key"),
        ("sk_nobody_knows_this_one", None, "the provider does not know that key"),
        (PUBLIC, None, "it is not a secret key"),
        ("dk_a_developers_own_key", None, "that is a developer key"),
        ("two words", None, "that is not a key"),
        (SECRET, SECRET, "that is a secret key"),
        (SECRET, "sk_another_secret_key", "that is a secret key"),
        (SECRET, "odd_name_but_it_may_delete", "it is a secret key"),
        (SECRET, "$(rm -rf ~)", "that is not a key"),
    ],
)
def test_a_key_that_will_not_do_is_refused_in_words_and_nothing_is_saved(
    desk: Desk, first: str, second: str | None, words: str
) -> None:
    desk.door.secret.add("odd_name_but_it_may_delete")
    before = desk.keys.read_text()
    code, said = desk.run("on", *([first] if second is None else [first, second]))
    assert code == 1 and words in said and "Nothing was changed" in said
    assert desk.keys.read_text() == before
    assert first not in said and (second is None or second not in said)  # never repeated back
    # A key that may look and not delete leaves its made-up buyer behind. The next try,
    # with a key that may, takes it away.
    assert len(desk.door.buyers) == (1 if first == PUBLIC else 0)
    assert desk.run("on", SECRET, PUBLIC)[0] == 0 and desk.door.buyers == set()


def test_a_secret_key_can_never_be_saved_as_the_one_handed_to_phones(desk: Desk) -> None:
    """The worst mistake this command could let through: a key that may delete any
    customer and grant any plan, sent to every phone that has the app."""
    check = KeyCheck(http=desk.door)
    for wrong in (SECRET, "sk_anything", "dk_anything"):
        with pytest.raises(KeyRefused):
            check.public(wrong, SECRET)
    desk.door.secret.add("appl_mislabelled_and_secret")
    with pytest.raises(KeyRefused, match="may delete a customer"):
        check.public("appl_mislabelled_and_secret", SECRET)
    assert check.public(PUBLIC, SECRET) is True and desk.door.buyers == set()


def test_a_key_for_the_app_already_in_the_settings_is_tried_and_kept(
    svc: Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    desk = Desk(svc, tmp_path, monkeypatch, capsys)  # its settings name appl_the_public_key
    desk.door.public.add("appl_the_public_key")
    code, said = desk.run("on", SECRET)  # one answer: the app's key is not asked for
    assert code == 0 and "already holds one" in said
    assert desk.saved()[APP_KEY_ENV] == "appl_the_public_key"


def test_an_apps_key_the_provider_does_not_answer_to_is_kept_with_a_warning(desk: Desk) -> None:
    code, said = desk.run("on", SECRET, "appl_copied_only_in_par")
    assert code == 0 and desk.saved()[APP_KEY_ENV] == "appl_copied_only_in_par"
    assert "did not" in said and "paracosm purchases on --again" in said


def test_when_the_provider_cannot_be_asked_nothing_is_saved(desk: Desk) -> None:
    desk.door.down = True
    before = desk.keys.read_text()
    code, said = desk.run("on", SECRET, PUBLIC)
    assert code == 1 and "could not be asked just now" in said
    assert desk.keys.read_text() == before


def test_with_no_answer_at_all_nothing_is_saved(desk: Desk) -> None:
    code, said = desk.run("on", "")
    assert code == 2 and "No key was given" in said and KEY_ENV not in desk.saved()


def test_the_command_says_whether_a_notice_was_heard_or_turned_away(
    svc: Services, tmp_path: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    from paracosm.admin import cli

    value = "the-value-made-by-the-command"
    shop = Shop(svc, tmp_path, clock, **{AUTH_ENV: value, SIGNING_ENV: ""})
    svc.switches.set("apple_payments", False)
    for name, held in ((KEY_ENV, SECRET), (AUTH_ENV, value), (APP_KEY_ENV, PUBLIC)):
        monkeypatch.setenv(name, held)
    monkeypatch.delenv(SIGNING_ENV, raising=False)

    def status() -> str:
        assert cli.cmd_purchases(argparse.Namespace(action="status", again=False), svc) == 0
        return capsys.readouterr().out

    test = {"api_version": "1.0", "event": {"id": "EVT-test", "type": "TEST"}}
    try:
        said = status()
        assert "set up, and nothing is on sale" in said and "nothing heard yet" in said
        assert "the app is handed its own key:                     yes" in said
        # The value pasted wrong at the provider: its test is turned away, and that is said.
        assert shop.post(test, sign=False, headers={"Authorization": "pasted-wrong"})[0] == 401
        said = status()
        assert "a notice was turned away a minute ago (not from the purchase provider)" in said
        assert "paracosm purchases on" in said
        # Pasted right: with the word Bearer in front of it or without, it is the same value.
        clock.advance(120)
        assert shop.post(test, sign=False, headers={"Authorization": f"Bearer {value}"})[0] == 200
        assert "a test was heard a minute ago" in status()
        clock.advance(3 * 3600)
        shop.provider.buy(shop.buyer, WORLDBUILDER)
        assert (
            shop.notice("INITIAL_PURCHASE", sign=False, headers={"Authorization": value})[0] == 200
        )
        shop.work()
        said = status()
        assert "a notice was heard a minute ago" in said
        assert "plans held through the app now:                    1" in said
        # Anyone can knock at that address: it is written down once a minute at most.
        for _ in range(5):
            shop.post(test, sign=False, headers={"Authorization": "no"})
        first = json.loads(svc.db.kv_get(REFUSED_KEY) or "{}")["at"]
        clock.advance(30)
        shop.post(test, sign=False, headers={"Authorization": "no"})
        assert json.loads(svc.db.kv_get(REFUSED_KEY) or "{}")["at"] == first
        assert json.loads(svc.db.kv_get(HEARD_KEY) or "{}")["kind"] == "INITIAL_PURCHASE"
        # On sale, and then off again: plans already bought go on.
        svc.switches.set("apple_payments", True)
        assert "Purchases in the app: on sale." in status()
        assert cli.cmd_purchases(argparse.Namespace(action="off", again=False), svc) == 0
        assert "Plans already bought go on" in capsys.readouterr().out
        assert not svc.switches.get("apple_payments") and shop.standing() == "Worldbuilder"
    finally:
        shop.rig.api.stop()


def test_the_app_is_handed_the_key_from_the_keys_file_before_the_one_in_the_settings(
    svc: Services, tmp_path: Path, clock: FakeClock
) -> None:
    shop = Shop(svc, tmp_path, clock)
    try:
        assert shop.plans()["sdk_key"] == "appl_the_public_key"  # the setting, as before
        shop.store.env = {**shop.store.env, APP_KEY_ENV: PUBLIC}
        assert shop.plans()["sdk_key"] == PUBLIC
    finally:
        shop.rig.api.stop()


def test_the_checker_says_when_the_app_has_no_key_of_its_own(
    tmp_path: Path, home: Path, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin import doctor as doctoring
    from paracosm.game.demo import demo_library

    monkeypatch.setenv("PARACOSM_BOT_TOKEN", TOKEN)
    path = tmp_path / "bare.toml"
    path.write_text('[access]\nmode = "open"\n')
    bare = build_services(load_config(path, home=home), clock)
    try:
        bare.switches.set("apple_payments", True)

        def line(env: dict[str, str]) -> tuple[str, str]:
            checks = doctoring.Doctor(bare, demo_library(), env=env).run()
            found = next(c for c in checks if c.name == "app purchases")
            return found.status, found.detail

        status, words = line({KEY_ENV: SECRET, AUTH_ENV: AUTH})
        assert status == "WARN" and "handed no key of its own" in words
        assert line({KEY_ENV: SECRET, AUTH_ENV: AUTH, APP_KEY_ENV: PUBLIC})[0] == "PASS"
    finally:
        bare.close()


# -- two askers at the same instant ---------------------------------------------------------------


def _together(shop: Shop, monkeypatch: pytest.MonkeyPatch, slow: str, work: Any) -> list[Any]:
    """Run ``work`` in two threads so that the second starts while the first is in the
    middle of writing: the first waits, inside ``slow``, until the second is under way.
    Returns what each raised or returned."""
    import threading
    import time

    sales = shop.svc.sales
    real = getattr(sales, slow)
    second_started, entered = threading.Event(), threading.Event()

    def held(*args: Any, **kwargs: Any) -> Any:
        if not entered.is_set():
            entered.set()
            second_started.wait(5)
            time.sleep(0.2)  # the second is now reading, or waiting for the books
        return real(*args, **kwargs)

    monkeypatch.setattr(sales, slow, held)
    out: list[Any] = [None, None]

    def run(slot: int) -> None:
        if slot == 1:
            entered.wait(5)
            second_started.set()
        try:
            out[slot] = work()
        except Exception as wrong:  # what the test is about
            out[slot] = wrong

    threads = [threading.Thread(target=run, args=(slot,)) for slot in (0, 1)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return out


def test_the_app_asking_and_the_notice_arriving_together_write_a_plan_once(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Found by the drill, once in forty runs: the app asks the game to look just as the
    notice of the same purchase is being worked on. Both used to read "nothing here yet",
    and the second to write failed."""
    shop.provider.buy(shop.buyer, WORLDBUILDER)
    done = _together(shop, monkeypatch, "_write_store_payment",
                     lambda: shop.store.reconcile(shop.buyer))  # fmt: skip
    assert not any(isinstance(one, Exception) for one in done), done
    assert sorted(one["plans"] for one in done) == [1, 1]  # each found the plan in place
    assert len(shop.payments()) == 1 and shop.standing() == "Worldbuilder"
    assert len(shop.svc.sales.store_plans("apple", shop.buyer)) == 1
    shop.work()
    assert sum("Worldbuilder" in said for said in shop.said()) == 1  # and thanked once


def test_something_bought_once_is_written_once_however_many_ask_together(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop.provider.once(shop.buyer, CHRONICLE)
    done = _together(shop, monkeypatch, "_write_store_payment",
                     lambda: shop.store.reconcile(shop.buyer))  # fmt: skip
    assert not any(isinstance(one, Exception) for one in done), done
    assert sorted(one["once"] for one in done) == [0, 1]
    assert [p.kind for p in shop.payments()] == ["once"]


def test_word_of_one_refund_arriving_twice_at_once_counts_once(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    charge = shop.provider.buy(shop.buyer, WORLDBUILDER)
    shop.sync()
    sales = shop.svc.sales
    done = _together(shop, monkeypatch, "_lock_lost",
                     lambda: sales.refunded("apple", f"apple:{charge}"))  # fmt: skip
    assert sorted(done) == [False, True]  # true the first time, and only then
    assert shop.standing() == "Visitor"
    # A refund is counted against repeat refunders. Counted twice, one would look like two.
    from paracosm.billing.sales import REFUNDS_FLAG

    assert shop.svc.sales.flags.get(shop.player, REFUNDS_FLAG) == "1"
