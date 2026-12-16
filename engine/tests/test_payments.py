"""Money on Telegram: every shape of update a purchase can produce, and what each one does.

The fake Telegram behaves as the Bot API's payment calls are documented to: a checkout is
a question the bot has ten seconds to answer, a charge arrives as a message, a renewal is
another charge with a later date, and a cancellation or a failed renewal names the plan
only by its buyer and its payload.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.admin.alarms import Alarms
from paracosm.app import Services, build_services
from paracosm.billing.plans import PERIOD_SECONDS
from paracosm.billing.sales import Subscription, make_payload, outage_days, parse_payload
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.store.identities import Player

ALICE, BOB, CARA = 111, 222, 333
DAY = 86_400.0
GRACE = 2 * DAY


@pytest.fixture
def open_config(tmp_path: Path, home: Path) -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(open_config: Config, clock: FakeClock) -> Iterator[Services]:
    services = build_services(open_config, clock)
    services.switches.set("payments_enabled", True)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, confirmed=[ALICE, BOB, CARA], plans=True)
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara"), (999, "Maker")):
        bench.tg.add_user(user, name)
    return bench


def player(bench: Bench, user: int = ALICE) -> Player:
    return bench.services.identities.player_for("telegram", user)


def checkout(bench: Bench, user: int, plan: str) -> str:
    """Ask for the plans, choose one, and return where to pay for it."""
    bench.say(user, user, "/plans")
    bench.tap_label(user, user, plan)
    return bench.link(user)


def pay(bench: Bench, user: int, link: str) -> dict[str, Any]:
    """Press Pay. Returns how the checkout went."""
    query = bench.tg.pay(link, user)
    bench.pump()
    return bench.tg.checkouts[query]


def subscribe(bench: Bench, user: int = ALICE, plan: str = "Resident") -> Subscription:
    result = pay(bench, user, checkout(bench, user, plan))
    assert result["ok"], result
    sub = bench.services.sales.current(player(bench, user).id)
    assert sub is not None
    return sub


def plan_name(bench: Bench, user: int = ALICE) -> str:
    standing = bench.services.entitlements.standing(player(bench, user))
    return standing.plan.name if standing.plan else "Visitor"


def said(bench: Bench, user: int = ALICE) -> str:
    return "\n".join(bench.tg.texts(user))


def calls(bench: Bench, method: str) -> list[dict[str, Any]]:
    return [args for name, args in bench.tg.calls if name == method]


def tick(bench: Bench) -> None:
    """An hour's chore: reminders and endings, and whatever they have to say."""
    bench.services.sales.sweep()
    bench.run_jobs()


# -- buying ------------------------------------------------------------------------------------


def test_a_plan_is_bought_from_the_card_to_the_thank_you(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Resident")
    card = bench.last(ALICE)
    assert "Resident: 250 Stars now, then every 30 days until you stop it" in card.text
    assert "accept the /terms" in card.text and card.buttons()[0]["text"] == "⭐ Pay 250 Stars"
    invoice = bench.tg.invoices[link]
    assert (invoice.amount, invoice.period, invoice.title) == (250, 2_592_000, "Resident")
    order_id, product = parse_payload(invoice.payload) or ("", "")
    assert product == "plan:resident" and svc.sales.order(order_id) is not None

    result = pay(bench, ALICE, link)
    assert result["ok"] and result["charge_id"]
    assert plan_name(bench) == "Resident"
    sub = svc.sales.current(player(bench).id)
    assert sub is not None and sub.status == "active" and sub.stars == 250
    assert sub.expires_at == pytest.approx(clock.now() + PERIOD_SECONDS, abs=5)
    grant = svc.grants.get(sub.grant_id)
    assert grant is not None and grant.source == "stars"
    assert grant.expires_at == pytest.approx(sub.expires_at + GRACE)  # a renewal may run late
    payment = svc.sales.payment(result["charge_id"])
    assert payment is not None and payment.kind == "first" and payment.stars == 250
    assert payment.usd_received == pytest.approx(3.25)  # 65% of $4.99
    order = svc.sales.order(order_id)
    assert order is not None and order.status == "paid" and order.charge_id == result["charge_id"]
    thanks = bench.last(ALICE).text
    assert thanks.startswith("Thank you. You are a Resident now, and Founder No. 1")
    assert "It renews then, at this price for as long as you stay" in thanks
    names = [e["name"] for e in svc.events.recent(limit=30)]
    for name in ("offer.shown", "offer.tapped", "purchase.started", "purchase.completed"):
        assert name in names
    bench.say(ALICE, ALICE, "/plans")
    mine = bench.last(ALICE)
    assert "Your plan: Resident." in mine.text and "0 of 800 turns used" in mine.text
    assert "It renews on" in mine.text and "Founder No. 1." in mine.text
    labels = [b["text"] for b in mine.buttons()]
    assert labels == ["⭐ Worldbuilder · 750 Stars", "⏹ Stop renewing"]  # nothing to buy twice


def test_the_same_payment_told_twice_is_one_payment(bench: Bench) -> None:
    svc = bench.services
    sub = subscribe(bench)
    charge = bench.tg.charges[sub.first_charge_id]
    messages = len(bench.tg.bot_messages(ALICE))
    again = {
        "message": {
            "message_id": 9001, "date": int(charge.date),
            "chat": {"id": ALICE, "type": "private"}, "from": bench.tg.users[ALICE],
            "successful_payment": {
                "currency": "XTR", "total_amount": 250, "invoice_payload": charge.payload,
                "telegram_payment_charge_id": charge.id, "provider_payment_charge_id": "",
                "subscription_expiration_date": int(charge.expires or 0),
                "is_recurring": True, "is_first_recurring": True,
            },
        }
    }  # fmt: skip
    bench.tg.push_update(again)
    bench.pump()
    assert len(svc.sales.payments(player(bench).id)) == 1
    assert len(svc.sales.subscriptions(player(bench).id)) == 1
    assert len(bench.tg.bot_messages(ALICE)) == messages  # and one thank-you
    assert not calls(bench, "refundStarPayment")


def test_the_checkout_says_no_and_charges_nothing(bench: Bench) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Resident")

    def refused(user: int = ALICE) -> str:
        result = pay(bench, user, link)
        assert result["answered"] and result["ok"] is False and result["charge_id"] is None
        assert "Nothing was charged" in result["error"] or "Nothing more" in result["error"]
        return str(result["error"])

    assert "made for someone else" in refused(BOB)  # a forwarded link
    svc.switches.set("sales_stopped", True)
    assert "Buying is not open just now" in refused()
    svc.switches.set("sales_stopped", False)
    svc.switches.set("payments_enabled", False)
    assert "Buying is not open just now" in refused()
    svc.switches.set("payments_enabled", True)
    resident = svc.catalogue.plans["resident"]
    svc.catalogue.plans["resident"] = replace(resident, stars=300)
    assert "price has changed" in refused()
    svc.catalogue.plans["resident"] = replace(resident, enabled=False)
    assert "not on sale just now" in refused()
    svc.catalogue.plans["resident"] = resident
    svc.identities.set_status(player(bench).id, "restricted")
    assert "This account is paused" in refused()
    svc.identities.set_status(player(bench).id, "active")
    assert not svc.sales.payments() and plan_name(bench) == "Visitor"
    assert svc.events.count("purchase.refused") == 6
    assert pay(bench, ALICE, link)["ok"]  # and with nothing in the way, it goes through


def test_a_made_up_checkout_is_refused(bench: Bench) -> None:
    tg = bench.tg
    from paracosm.telegram.fake import FakeInvoice

    for payload in ("garbage", make_payload("or_0000000000000000", "plan:resident")):
        tg.invoices["forged"] = FakeInvoice("forged", "Resident", "d", payload, 250, 2_592_000)
        result = pay(bench, ALICE, "forged")
        assert result["ok"] is False and "out of date" in result["error"]


def test_a_checkout_is_answered_at_once_even_while_the_table_is_busy(bench: Bench) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Resident")
    table = svc.identities.find_table("telegram", ALICE)
    assert table is not None
    release = threading.Event()
    busy = svc.queues.submit(table.id, lambda: release.wait(20))  # a turn that takes its time
    try:
        query = bench.tg.pay(link, ALICE)
        bench.poller.poll_once(timeout=0)  # the question is answered on the way in
        assert bench.tg.checkouts[query]["ok"] is True
        bench.poller.poll_once(timeout=0)  # and so is the charge that follows
        assert plan_name(bench) == "Resident"
    finally:
        release.set()
        busy.result(timeout=20)
    bench.pump()
    assert "Thank you. You are a Resident now" in said(bench)  # the words wait their turn


def test_a_checkout_answered_too_late_charges_nothing(bench: Bench, clock: FakeClock) -> None:
    link = checkout(bench, ALICE, "Resident")
    query = bench.tg.pay(link, ALICE)
    clock.advance(11)  # Telegram waits ten seconds
    bench.pump()
    assert bench.tg.checkouts[query]["charge_id"] is None
    assert plan_name(bench) == "Visitor" and not bench.services.sales.payments()


def test_a_payment_that_cannot_be_written_down_is_kept_and_tried_again(bench: Bench) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Resident")
    real = bench.frontend.stars.payment
    failures = []

    def broken(user_id: int | str, payment: Any) -> None:
        failures.append(payment)
        raise OSError("the disk is full")

    bench.frontend.stars.payment = broken  # type: ignore[method-assign]
    pay(bench, ALICE, link)
    assert failures and plan_name(bench) == "Visitor"
    waiting = svc.db.scalar("SELECT COUNT(*) FROM inbox WHERE done_at IS NULL")
    assert waiting == 1  # the update was not thrown away
    bench.frontend.stars.payment = real  # type: ignore[method-assign]
    assert bench.poller.replay_pending() == 1  # the next start picks it up
    bench.pump()
    assert plan_name(bench) == "Resident" and len(svc.sales.payments()) == 1


# -- renewing ----------------------------------------------------------------------------------


def test_a_renewal_moves_the_date_and_starts_the_allowances_afresh(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    pid = player(bench).id
    svc.allowances.use(pid, "turns", 500, idem="played")
    assert svc.entitlements.standing(player(bench)).left("turns") == 300
    clock.advance(30 * DAY)
    charge_id = bench.tg.renew(ALICE, sub.payload)
    bench.pump()
    renewed = svc.sales.subscription(sub.id)
    assert renewed is not None and renewed.status == "active"
    assert renewed.expires_at == pytest.approx(sub.expires_at + PERIOD_SECONDS)
    assert renewed.last_charge_id == charge_id and renewed.first_charge_id == sub.first_charge_id
    payment = svc.sales.payment(charge_id)
    assert payment is not None and payment.kind == "renewal"
    assert svc.entitlements.standing(player(bench)).left("turns") == 800
    assert "Resident renewed: 250 Stars" in bench.last(ALICE).text
    assert svc.events.count("subscription.renewed") == 1
    assert len(svc.sales.subscriptions(pid)) == 1


def test_a_late_renewal_does_not_hand_out_a_fresh_month_in_the_meantime(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    pid = player(bench).id
    svc.allowances.use(pid, "turns", 800, idem="all of it")
    clock.advance(30 * DAY + 3600)  # past the date, inside the grace, no renewal yet
    standing = svc.entitlements.standing(player(bench))
    assert standing.held is not None and standing.plan is None  # still last month's count
    bench.tg.renew(ALICE, sub.payload)
    bench.pump()
    assert svc.entitlements.standing(player(bench)).left("turns") == 800


def test_a_renewal_while_the_bot_was_down_is_found_in_telegrams_own_books(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    clock.advance(30 * DAY)
    charge_id = bench.tg.renew(ALICE, sub.payload, deliver=False)  # nobody told the bot
    assert svc.sales.payment(charge_id) is None
    found = bench.frontend.stars.reconcile()
    bench.run_jobs()
    assert found == {"read": 2, "payments": 1, "refunds": 0}
    payment = svc.sales.payment(charge_id)
    assert payment is not None and payment.kind == "renewal" and payment.found_by == "reconcile"
    renewed = svc.sales.subscription(sub.id)
    assert renewed is not None and renewed.expires_at == pytest.approx(
        sub.expires_at + PERIOD_SECONDS, abs=5
    )
    assert plan_name(bench) == "Resident" and "Resident renewed" in bench.last(ALICE).text
    again = bench.frontend.stars.reconcile()  # reading the books twice changes nothing
    assert again["payments"] == 0 and len(svc.sales.payments()) == 2
    assert svc.events.count("ops.reconciled") == 2


def test_a_first_payment_whose_update_was_lost_is_granted_from_the_books(bench: Bench) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Worldbuilder")
    bench.tg.pay(link, ALICE)
    bench.poller.poll_once(timeout=0)  # the checkout is answered, the buyer is charged
    assert bench.tg.lose_updates() >= 1  # and the bot dies before it hears so, for days
    assert plan_name(bench) == "Visitor"
    restarted = bench.restart(plans=True)
    found = restarted.frontend.stars.reconcile()
    restarted.run_jobs()
    assert found["payments"] == 1 and plan_name(restarted) == "Worldbuilder"
    sub = svc.sales.current(player(bench).id)
    assert sub is not None and sub.status == "active"
    assert "Thank you. You are a Worldbuilder now" in said(restarted)


def test_a_reminder_goes_out_three_days_before_a_renewal_and_only_once(
    bench: Bench, clock: FakeClock
) -> None:
    sub = subscribe(bench)
    clock.advance(26 * DAY)
    tick(bench)
    assert "A reminder" not in said(bench)
    clock.advance(1.5 * DAY)
    tick(bench)
    tick(bench)
    reminders = [t for t in bench.tg.texts(ALICE) if t.startswith("A reminder: Resident renews")]
    assert len(reminders) == 1
    assert "250 Stars" in reminders[0] and "top up beforehand" in reminders[0]
    clock.advance(2.5 * DAY)
    bench.tg.renew(ALICE, sub.payload)
    bench.pump()
    clock.advance(27.5 * DAY)
    tick(bench)
    assert len([t for t in bench.tg.texts(ALICE) if t.startswith("A reminder")]) == 2


# -- a renewal that fails, and a plan that is stopped ------------------------------------------


def test_a_failed_renewal_keeps_the_plan_through_the_grace_then_ends_it(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    clock.advance(30 * DAY)
    bench.tg.subscription_event(ALICE, sub.payload, "failed")
    bench.pump()
    failed = svc.sales.subscription(sub.id)
    assert failed is not None and failed.status == "failed"
    assert "Resident could not renew" in bench.last(ALICE).text
    assert "Star balance was short" in bench.last(ALICE).text
    assert [b["text"] for b in bench.last(ALICE).buttons()] == ["⭐ See the plans"]
    clock.advance(DAY)
    tick(bench)
    assert plan_name(bench) == "Resident"  # still inside the grace
    clock.advance(DAY + 60)
    tick(bench)
    ended = svc.sales.subscription(sub.id)
    assert ended is not None and ended.status == "ended" and plan_name(bench) == "Visitor"
    assert "Resident has ended. Your stories are saved" in bench.last(ALICE).text
    lapsed = svc.events.recent("subscription.lapsed")
    assert len(lapsed) == 1 and lapsed[0]["props"]["why"] == "no renewal"
    assert svc.events.count("subscription.failed") == 1


def test_after_a_failed_renewal_the_plan_can_be_bought_again_at_once(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    clock.advance(30 * DAY)
    bench.tg.subscription_event(ALICE, sub.payload, "failed")
    bench.pump()
    fresh = subscribe(bench)  # not refused as "you already have it"
    assert fresh.id != sub.id and fresh.status == "active"
    old = svc.sales.subscription(sub.id)
    assert old is not None and old.status == "ended"  # replaced, not kept beside it
    assert not calls(bench, "refundStarPayment") and plan_name(bench) == "Resident"


def test_a_cancelled_plan_runs_to_its_date_and_not_a_day_longer(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    clock.advance(10 * DAY)
    bench.tg.subscription_event(ALICE, sub.payload, "canceled")
    bench.pump()
    cancelled = svc.sales.subscription(sub.id)
    assert cancelled is not None and cancelled.status == "cancelled"
    assert "Renewal of Resident is off. It runs to" in bench.last(ALICE).text
    grant = svc.grants.get(sub.grant_id)
    assert grant is not None and grant.expires_at == pytest.approx(sub.expires_at)  # no grace
    assert plan_name(bench) == "Resident"
    bench.say(ALICE, ALICE, "/plans")
    assert "It runs to" in bench.last(ALICE).text and "will not renew" in bench.last(ALICE).text

    bench.tg.subscription_event(ALICE, sub.payload, "active")  # they changed their mind
    bench.pump()
    resumed = svc.sales.subscription(sub.id)
    assert resumed is not None and resumed.status == "active"
    assert "Resident will renew again" in bench.last(ALICE).text
    bench.tg.subscription_event(ALICE, sub.payload, "canceled")
    bench.pump()

    clock.advance(20 * DAY - 60)
    tick(bench)
    assert plan_name(bench) == "Resident"
    clock.advance(120)
    tick(bench)
    assert plan_name(bench) == "Visitor"
    assert "Resident has ended" in bench.last(ALICE).text
    assert "A reminder" not in said(bench)  # nothing renews, so nothing is reminded
    assert svc.events.recent("subscription.lapsed")[0]["props"]["why"] == "cancelled"


def test_renewal_is_stopped_from_the_plans_card(bench: Bench) -> None:
    svc = bench.services
    sub = subscribe(bench)
    bench.say(ALICE, ALICE, "/plans")
    bench.tap_label(ALICE, ALICE, "Stop renewing")
    assert "Stop Resident renewing? It runs to" in bench.last(ALICE).text
    bench.tap_label(ALICE, ALICE, "Yes, stop renewing")
    assert "Renewal is off. Resident runs to" in bench.last(ALICE).text
    assert calls(bench, "editUserStarSubscription") == [
        {"user_id": ALICE, "telegram_payment_charge_id": sub.first_charge_id, "is_canceled": True}
    ]
    stopped = svc.sales.subscription(sub.id)
    assert stopped is not None and stopped.status == "cancelled"
    assert bench.tg.star_subscriptions[(ALICE, sub.payload)]["canceled"] is True
    assert plan_name(bench) == "Resident"  # to the end of what was paid for


def test_stopping_is_tried_again_when_telegram_is_out_of_reach(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    bench.tg.fail_next("editUserStarSubscription", "unreachable")
    svc.sales.ask_stop(sub.id)
    bench.run_jobs()
    waiting = svc.sales.subscription(sub.id)
    assert waiting is not None and waiting.status == "active"  # not yet confirmed
    clock.advance(61)
    bench.run_jobs()
    done = svc.sales.subscription(sub.id)
    assert done is not None and done.status == "cancelled"


# -- changing plan -----------------------------------------------------------------------------


def test_an_upgrade_starts_at_once_and_stops_the_smaller_plan_renewing(bench: Bench) -> None:
    svc = bench.services
    small = subscribe(bench, plan="Resident")
    link = checkout(bench, ALICE, "Worldbuilder")
    note = bench.last(ALICE).text
    assert "Worldbuilder starts today at its full price, and Resident stops renewing" in note
    assert "The days left on Resident are not refunded" in note
    assert pay(bench, ALICE, link)["ok"]
    assert plan_name(bench) == "Worldbuilder"
    pid = player(bench).id
    big = svc.sales.current(pid)
    assert big is not None and big.product == "plan:worldbuilder" and big.stars == 750
    old = svc.sales.subscription(small.id)
    assert old is not None and old.status == "cancelled"  # it will not charge again
    stops = calls(bench, "editUserStarSubscription")
    assert [c["telegram_payment_charge_id"] for c in stops] == [small.first_charge_id]
    assert not calls(bench, "refundStarPayment")  # giving money back is the maker's call
    desk = [i for i in svc.desk.items() if i.kind == "payment"]
    assert len(desk) == 1 and f"paracosm refund {small.last_charge_id}" in desk[0].text
    assert "within three days of paying for Resident" in desk[0].text
    assert svc.entitlements.standing(player(bench)).left("premium_turns") == 250


def test_a_move_to_a_smaller_plan_waits_for_the_one_in_hand_to_end(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    big = subscribe(bench, plan="Worldbuilder")
    bench.say(ALICE, ALICE, "/plans")
    bench.tap_label(ALICE, ALICE, "Move down to Resident")
    asked = bench.last(ALICE).text
    assert "Move down to Resident when Worldbuilder ends on" in asked
    assert "Nothing is charged until you pay it" in asked
    assert len(bench.tg.invoices) == 1  # no checkout was opened for it yet
    bench.tap_label(ALICE, ALICE, "Yes, Resident from then")
    assert "Worldbuilder runs to" in bench.last(ALICE).text
    waiting = svc.sales.subscription(big.id)
    assert waiting is not None and waiting.status == "cancelled"
    assert waiting.change_to == "plan:resident" and plan_name(bench) == "Worldbuilder"
    assert not calls(bench, "refundStarPayment")

    clock.advance(30 * DAY + 60)
    tick(bench)
    offer = bench.last(ALICE)
    assert "Worldbuilder has ended. As you asked, here is Resident" in offer.text
    assert [b["text"] for b in offer.buttons()] == ["⭐ Pay 250 Stars"]
    assert plan_name(bench) == "Visitor"  # nothing was charged on their behalf
    assert pay(bench, ALICE, bench.link(ALICE))["ok"]
    assert plan_name(bench) == "Resident"


def test_a_second_copy_of_a_plan_is_refused_at_the_checkout(bench: Bench) -> None:
    svc = bench.services
    first_link = checkout(bench, ALICE, "Resident")
    assert pay(bench, ALICE, first_link)["ok"]
    with svc.db.tx() as conn:  # an old card's button, pressed after the plan was bought
        conn.execute("UPDATE orders SET status = 'open' WHERE status = 'paid'")
    order = svc.sales.open_order(player(bench).id, "plan:resident", "telegram")
    link = bench.frontend.stars.checkout(order, "Resident", "again")
    result = pay(bench, ALICE, link)
    assert result["ok"] is False and "You already have Resident, to" in result["error"]
    smaller = svc.sales.open_order(player(bench).id, "plan:resident", "telegram")
    subscribe(bench, plan="Worldbuilder")
    result = pay(bench, ALICE, bench.frontend.stars.checkout(smaller, "Resident", "smaller"))
    assert result["ok"] is False and "Your Worldbuilder plan runs to" in result["error"]
    assert len(svc.sales.payments()) == 2


def test_a_charge_for_a_plan_already_held_is_refunded_without_being_asked(
    bench: Bench,
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    pid = player(bench).id
    order = svc.sales.open_order(pid, "plan:resident", "telegram")
    link = bench.frontend.stars.checkout(order, "Resident", "a second one")
    # Telegram charges without the checkout having been refused: a race, or a fault.
    with bench.tg._cond:
        charge = bench.tg._charge(ALICE, bench.tg.invoices[link], first=True)
    bench.pump()
    assert calls(bench, "refundStarPayment") == [
        {"user_id": ALICE, "telegram_payment_charge_id": charge.id}
    ]
    assert bench.tg.charges[charge.id].refunded
    assert {"user_id": ALICE, "telegram_payment_charge_id": charge.id, "is_canceled": True} in (
        calls(bench, "editUserStarSubscription")
    )  # the second plan Telegram began must not renew
    duplicate = svc.sales.payment(charge.id)
    assert duplicate is not None and duplicate.kind == "duplicate"
    assert duplicate.refunded_at is not None
    assert len(svc.sales.subscriptions(pid)) == 1 and plan_name(bench) == "Resident"
    still = svc.sales.subscription(sub.id)
    assert still is not None and still.status == "active"  # the plan they have is untouched
    assert "which you already have. That charge is being refunded now" in said(bench)
    assert "has ended" not in said(bench)
    assert svc.flags.get(pid, "refunds") is None  # our mistake to mend, not theirs to carry
    assert any("refunded on its own" in item.text for item in svc.desk.items())
    assert svc.sales.receipts_usd(0) == pytest.approx(3.25)


def test_the_same_checkout_paid_twice_is_one_plan_and_the_second_charge_goes_back(
    bench: Bench,
) -> None:
    svc = bench.services
    link = checkout(bench, ALICE, "Resident")
    assert pay(bench, ALICE, link)["ok"]
    sub = svc.sales.current(player(bench).id)
    assert sub is not None
    # The checkout cannot tell a renewal from a second press of Pay, so it lets both
    # through. The charge that follows says which it was.
    second = pay(bench, ALICE, link)
    assert second["ok"] and second["charge_id"] != sub.first_charge_id
    assert calls(bench, "refundStarPayment") == [
        {"user_id": ALICE, "telegram_payment_charge_id": second["charge_id"]}
    ]
    same = svc.sales.subscription(sub.id)
    assert same is not None and same.expires_at == sub.expires_at and same.status == "active"
    assert same.last_charge_id == sub.first_charge_id  # it was not taken for a renewal
    assert len(svc.sales.subscriptions(player(bench).id)) == 1


# -- money given back --------------------------------------------------------------------------


def test_a_refund_ends_the_plan_at_once(bench: Bench) -> None:
    svc = bench.services
    sub = subscribe(bench)
    pid = player(bench).id
    svc.sales.ask_refund(sub.first_charge_id, "asked within three days")
    assert plan_name(bench) == "Resident"  # until Telegram has given it back
    bench.run_jobs()
    bench.pump()
    assert calls(bench, "refundStarPayment") == [
        {"user_id": ALICE, "telegram_payment_charge_id": sub.first_charge_id}
    ]
    ended = svc.sales.subscription(sub.id)
    assert ended is not None and ended.status == "refunded" and plan_name(bench) == "Visitor"
    payment = svc.sales.payment(sub.first_charge_id)
    assert payment is not None and payment.refunded_at is not None
    assert payment.refund_reason == "asked within three days"
    assert "250 Stars have been refunded to you, and Resident" in said(bench)
    assert said(bench).count("have been refunded") == 1  # told once, however it is heard of
    assert calls(bench, "editUserStarSubscription")  # and it will not charge again
    assert svc.flags.get(pid, "refunds") == "1" and svc.events.count("purchase.refunded") == 1
    assert svc.sales.receipts_usd(0) == 0.0
    assert svc.sales.founder(pid) is not None  # the number stays theirs
    lost = svc.sales.founder(pid)
    assert lost is not None and lost.lock_lost_at is not None  # the kept price does not


def test_a_refund_made_at_telegram_is_heard_of_either_way(bench: Bench) -> None:
    svc = bench.services
    sub = subscribe(bench)
    bench.tg.refund_from_telegram(sub.first_charge_id)  # the update arrives
    bench.pump()
    assert plan_name(bench) == "Visitor"
    other = subscribe(bench, BOB)
    bench.tg.refund_from_telegram(other.first_charge_id, deliver=False)  # this one does not
    assert plan_name(bench, BOB) == "Resident"
    found = bench.frontend.stars.reconcile()
    assert found["refunds"] == 1 and plan_name(bench, BOB) == "Visitor"
    refunded = svc.sales.subscription(other.id)
    assert refunded is not None and refunded.status == "refunded"


def test_a_refund_telegram_will_not_make_lands_on_the_makers_desk(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    bench.tg.fail_next("refundStarPayment", "server", times=3)
    svc.sales.ask_refund(sub.first_charge_id, "asked")
    for _ in range(3):
        bench.run_jobs()
        clock.advance(301)
    assert plan_name(bench) == "Resident"  # nothing is taken away for a refund not made
    assert any("would not refund charge" in item.text for item in svc.desk.items())


# -- single purchases --------------------------------------------------------------------------


def sell_chronicles(bench: Bench) -> None:
    catalogue = bench.services.catalogue
    catalogue.products["chronicle"] = replace(catalogue.products["chronicle"], enabled=True)


def buy_chronicle(bench: Bench, user: int = ALICE) -> dict[str, Any]:
    bench.say(user, user, "/plans")
    card = bench.last(user)
    bench.tg.user_taps(user, user, card.message_id, "c1:0:buy:chronicle")
    bench.pump()
    return pay(bench, user, bench.link(user))


def test_a_single_purchase_gives_one_credit_and_cannot_be_paid_twice(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/plans")
    bench.tg.user_taps(ALICE, ALICE, bench.last(ALICE).message_id, "c1:0:buy:chronicle")
    bench.pump()
    assert "Illustrated chronicle is not on sale just now" in bench.last(ALICE).text
    sell_chronicles(bench)
    result = buy_chronicle(bench)
    assert result["ok"]
    link = bench.link(ALICE)
    assert bench.tg.invoices[link].period is None and bench.tg.invoices[link].amount == 100
    pid = player(bench).id
    assert svc.allowances.unused(pid, "chronicle") == 1
    assert "Thank you: 100 Stars for Illustrated chronicle" in said(bench)
    again = pay(bench, ALICE, link)
    assert again["ok"] is False and "has already been paid" in again["error"]
    assert svc.allowances.spend_credit(pid, "chronicle", "campaign-1") == result["charge_id"]
    assert svc.allowances.spend_credit(pid, "chronicle", "campaign-1") == result["charge_id"]
    assert svc.allowances.unused(pid, "chronicle") == 0
    assert svc.allowances.spend_credit(pid, "chronicle", "campaign-2") is None
    assert plan_name(bench) == "Visitor" and svc.sales.founder(pid) is None  # not a plan


def test_a_refund_takes_back_a_credit_unless_it_was_used(bench: Bench) -> None:
    svc = bench.services
    sell_chronicles(bench)
    pid = player(bench).id
    unused = buy_chronicle(bench)["charge_id"]
    bench.tg.refund_from_telegram(unused)
    bench.pump()
    assert svc.allowances.unused(pid, "chronicle") == 0
    used = buy_chronicle(bench)["charge_id"]
    assert svc.allowances.spend_credit(pid, "chronicle", "campaign-1") == used
    bench.tg.refund_from_telegram(used)
    bench.pump()
    credit = svc.allowances.credits(pid, "chronicle")[-1]
    assert credit.used_for == "campaign-1" and credit.revoked_at is None  # what was made stays
    # Two refunds, and single purchases are closed on the account.
    bench.say(ALICE, ALICE, "/plans")
    bench.tg.user_taps(ALICE, ALICE, bench.last(ALICE).message_id, "c1:0:buy:chronicle")
    bench.pump()
    third = pay(bench, ALICE, bench.link(ALICE))
    assert third["ok"] is False
    assert "closed on this account after repeated refunds" in third["error"]


def test_a_day_pass_is_a_day_of_the_plan_inside_its_own_allowances(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    catalogue = svc.catalogue
    catalogue.products["daypass"] = replace(catalogue.products["daypass"], enabled=True)
    bench.say(ALICE, ALICE, "/plans")
    bench.tg.user_taps(ALICE, ALICE, bench.last(ALICE).message_id, "c1:0:buy:daypass")
    bench.pump()
    assert pay(bench, ALICE, bench.link(ALICE))["ok"]
    assert "Thank you: 150 Stars for Day pass. It starts now." in said(bench)
    standing = svc.entitlements.standing(player(bench))
    assert standing.plan is not None and standing.plan.name == "Worldbuilder"
    assert standing.allowance("turns") == 60 and standing.allowance("premium_turns") == 60
    assert standing.allowance("top_beats") == 0 and standing.allowance("chronicles") == 0
    assert svc.entitlements.table_size(player(bench)) == 3
    assert svc.entitlements.story_form(player(bench)) == "full"
    assert svc.entitlements.tier_for(player(bench), "narrator", "scene") == "premium"
    # It lists no worlds of its own, so the Visitor's weekly one still stands, built the
    # Visitor's way.
    assert svc.entitlements.tier_for(player(bench), "planner", "plan") == "default"
    assert svc.entitlements.may(player(bench), "build") is None
    svc.allowances.use(player(bench).id, "builds", 1, idem="this week's")
    refused = svc.entitlements.may(player(bench), "build")
    assert refused is not None and refused.key == "allowance.builds"
    svc.allowances.use(player(bench).id, "turns", 60, idem="a long day")
    assert plan_name(bench) == "Visitor"  # its sixty turns are its limit
    assert svc.sales.founder(player(bench).id) is None and not svc.sales.subscriptions(
        player(bench).id
    )
    clock.advance(DAY + 60)
    assert svc.entitlements.standing(player(bench)).held is None  # and a day is a day


# -- Founders ----------------------------------------------------------------------------------


def test_the_first_payers_are_numbered_and_pilot_players_come_first(bench: Bench) -> None:
    svc = bench.services
    pilot = svc.sales.enrol_founder(player(bench, CARA).id, "pilot")
    assert pilot is not None and pilot.number == 1 and pilot.source == "pilot"
    subscribe(bench, ALICE)
    subscribe(bench, BOB)
    numbers = {f.player_id: f.number for f in svc.sales.founders()}
    assert numbers == {
        player(bench, CARA).id: 1, player(bench, ALICE).id: 2, player(bench, BOB).id: 3,
    }  # fmt: skip
    assert "Founder No. 2" in said(bench, ALICE) and "Founder No. 3" in said(bench, BOB)
    assert svc.grants.has(player(bench, ALICE).id, "founder")
    again = svc.sales.enrol_founder(player(bench, ALICE).id, "payer")
    assert again is not None and again.number == 2  # a number is given once


def test_founder_numbers_for_payers_run_out(bench: Bench) -> None:
    svc = bench.services
    object.__setattr__(svc.catalogue, "founders", 1)
    subscribe(bench, ALICE)
    subscribe(bench, BOB)
    assert svc.sales.founder(player(bench, ALICE).id) is not None
    assert svc.sales.founder(player(bench, BOB).id) is None
    assert "Thank you. You are a Resident now: 250 Stars" in said(bench, BOB)
    assert "Founder" not in said(bench, BOB)


def test_a_founder_keeps_the_days_prices_until_their_plan_lapses(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench, ALICE)
    pid, other = player(bench, ALICE).id, player(bench, BOB).id
    plans = svc.catalogue.plans
    plans["worldbuilder"] = replace(plans["worldbuilder"], stars=900)  # prices go up
    plans["resident"] = replace(plans["resident"], stars=300)
    assert svc.sales.price_for(pid, "plan:worldbuilder") == 750  # kept for the Founder
    assert svc.sales.price_for(other, "plan:worldbuilder") == 900
    link = checkout(bench, ALICE, "Worldbuilder")
    assert bench.tg.invoices[link].amount == 750 and pay(bench, ALICE, link)["ok"]
    link = checkout(bench, BOB, "Resident")
    assert bench.tg.invoices[link].amount == 300
    # The plan lapses: the number stays, the kept prices end.
    for held in svc.sales.subscriptions(pid, live=True):
        bench.tg.subscription_event(ALICE, held.payload, "canceled")
    bench.pump()
    clock.advance(31 * DAY)
    tick(bench)
    founder = svc.sales.founder(pid)
    assert founder is not None and founder.number == 1 and founder.lock_lost_at is not None
    assert svc.sales.price_for(pid, "plan:worldbuilder") == 900
    assert sub.stars == 250


# -- outages -----------------------------------------------------------------------------------


def test_an_outage_gives_every_plan_its_days_back_once(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    sub = subscribe(bench)
    assert outage_days(3.9 * 3600, 4) == 0 and outage_days(4.1 * 3600, 4) == 1
    assert outage_days(30 * 3600, 4) == 2
    before = svc.grants.get(sub.grant_id)
    assert before is not None and before.expires_at is not None
    assert svc.sales.outage_credit(1, key="tuesday") == 1
    assert svc.sales.outage_credit(1, key="tuesday") == 0  # the same outage, counted once
    after = svc.grants.get(sub.grant_id)
    assert after is not None and after.expires_at == pytest.approx(before.expires_at + DAY)
    # The day survives a renewal, and is there when the plan finally ends.
    clock.advance(30 * DAY)
    bench.tg.renew(ALICE, sub.payload)
    bench.pump()
    bench.tg.subscription_event(ALICE, sub.payload, "canceled")
    bench.pump()
    renewed = svc.sales.subscription(sub.id)
    assert renewed is not None
    clock.advance(30 * DAY + 3600)  # an hour past what was paid for
    tick(bench)
    assert plan_name(bench) == "Resident"  # the day that was owed
    clock.advance(DAY)
    tick(bench)
    assert plan_name(bench) == "Visitor"


def test_a_bot_that_comes_back_after_hours_down_credits_the_plans(
    bench: Bench, clock: FakeClock
) -> None:
    from paracosm.admin.cli import credit_for_downtime

    svc = bench.services
    subscribe(bench)
    bench.poller.poll_once(timeout=0)  # the last sign of life
    clock.advance(3 * 3600)
    assert credit_for_downtime(svc) is None  # a short stop owes nothing
    clock.advance(2 * 3600)
    assert credit_for_downtime(svc) == (1, 1)
    assert credit_for_downtime(svc) is None  # and is not paid twice
    credited = svc.events.recent("ops.outage_credit")
    assert len(credited) == 1 and credited[0]["props"]["days"] == 1


def test_sales_stop_on_their_own_while_the_game_is_unwell_and_resume_after(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    sub = subscribe(bench)
    link = checkout(bench, BOB, "Resident")
    told: list[str] = []
    alarms = Alarms(svc, told.append)

    def unwell() -> None:
        bench.poller.poll_once(timeout=0)  # the loop itself is alive
        for _ in range(10):
            svc.events.log("turn.failed", error="ModelDown")

    unwell()
    assert alarms.check() == []  # one bad look is not an outage
    assert not svc.switches.get("sales_stopped")
    clock.advance(300)
    unwell()
    assert "sales_stopped" in alarms.check()
    assert svc.switches.get("sales_stopped") and "Sales are stopped" in told[-1]
    refused = pay(bench, BOB, link)
    assert refused["ok"] is False and "Buying is not open just now" in refused["error"]
    bench.say(BOB, BOB, "/plans")
    assert "Buying is paused for the moment" in bench.last(BOB).text

    clock.advance(5 * 3600)  # the trouble lasts the afternoon
    bench.poller.poll_once(timeout=0)
    assert "sales_resumed" in alarms.check()
    assert not svc.switches.get("sales_stopped")
    assert "Every plan was given 1 more day(s): 1 plans" in told[-1]
    credited = svc.sales.subscription(sub.id)
    assert credited is not None and credited.credit_days == 1
    assert pay(bench, BOB, link)["ok"]


def test_a_stop_the_maker_set_is_not_lifted_by_an_alarm(bench: Bench) -> None:
    svc = bench.services
    svc.switches.set("sales_stopped", True, by="owner")
    bench.poller.poll_once(timeout=0)
    assert Alarms(svc).check() == []
    assert svc.switches.get("sales_stopped")


def test_a_command_run_from_the_terminal_never_swallows_a_refund_it_cannot_make(
    bench: Bench, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paracosm.admin.cli import main
    from paracosm.core.jobs import JobRunner

    monkeypatch.delenv("PARACOSM_BOT_TOKEN", raising=False)
    svc = bench.services
    sub = subscribe(bench)
    svc.sales.ask_refund(sub.first_charge_id, "asked")
    refund_job = f"refund:{sub.first_charge_id}"
    assert svc.sales.jobs.status(refund_job) == "pending"
    # Something else is done from the terminal while the bot is stopped: an account is
    # deleted. That is done there and then, and the refund is left for the bot.
    other = player(bench, BOB)
    assert main(["--home", str(home), "player", "forget", other.id, "--yes"]) == 0
    assert svc.identities.find_player("telegram", BOB) is None
    assert svc.sales.jobs.status(refund_job) == "pending"
    # A runner takes only what it knows how to do.
    done: list[str] = []
    runner = JobRunner(svc.sales.jobs, {"something_else": lambda job: done.append(job.id)})
    assert runner.run_due() == 0 and svc.sales.jobs.status(refund_job) == "pending"
    bench.run_jobs()  # the bot, which can
    bench.pump()
    assert plan_name(bench) == "Visitor" and calls(bench, "refundStarPayment")


# -- leaving -----------------------------------------------------------------------------------


def test_deleting_an_account_stops_its_plan_from_charging_again(bench: Bench) -> None:
    svc = bench.services
    sub = subscribe(bench)
    pid = player(bench).id
    svc.allowances.use(pid, "turns", 5, idem="some")
    bench.say(ALICE, ALICE, "/deletemydata")
    bench.tap_label(ALICE, ALICE, "Delete everything")
    bench.run_jobs()
    assert calls(bench, "editUserStarSubscription") == [
        {"user_id": ALICE, "telegram_payment_charge_id": sub.first_charge_id, "is_canceled": True}
    ]
    assert svc.allowances.used(pid, "turns") == 0
    assert not svc.grants.active(pid)
    kept = svc.sales.payment(sub.first_charge_id)
    assert kept is not None and kept.stars == 250  # the record of the money stays
    assert kept.external_user_id == str(ALICE)  # with who paid, so it can still be refunded
    # ... and nothing left ties that person to the random id the cost ledger keeps.
    money = "".join(
        str(tuple(row))
        for table in ("payments", "subscriptions", "orders")
        for row in svc.db.query(f"SELECT * FROM {table}")
    )
    assert pid not in money and str(ALICE) in money
    # A charge that still arrives for it is given to nobody, and the maker is told.
    with bench.tg._cond:
        late = bench.tg._charge(ALICE, bench.tg.invoices[bench.link(ALICE)], first=False)
    bench.pump()
    stray = svc.sales.payment(late.id)
    assert stray is not None and stray.kind == "unknown" and stray.player_id is None
    assert any("could not place" in item.text for item in svc.desk.items())


def test_a_payment_the_game_cannot_place_goes_to_the_maker_not_into_the_void(
    bench: Bench,
) -> None:
    svc = bench.services
    from paracosm.telegram.fake import FakeInvoice

    bench.tg.invoices["odd"] = FakeInvoice("odd", "Something", "d", "not-ours", 42, None)
    with bench.tg._cond:
        charge = bench.tg._charge(ALICE, bench.tg.invoices["odd"], first=True)
    bench.pump()
    payment = svc.sales.payment(charge.id)
    assert payment is not None and payment.kind == "unknown" and payment.stars == 42
    notes = [item.text for item in svc.desk.items() if item.kind == "payment"]
    assert len(notes) == 1 and "could not place: 42 Stars" in notes[0]
    assert not svc.grants.active(player(bench).id)
    maker = "\n".join(bench.tg.texts(999))
    assert "could not place" in maker  # shown to the maker, in their own chat
