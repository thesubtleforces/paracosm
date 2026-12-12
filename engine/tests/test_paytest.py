"""The payment test: 1-Star prices for the maker alone, and what Telegram sends written down."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import Bench, make_bench
from paracosm.admin import doctor as doctoring
from paracosm.admin.cli import main
from paracosm.admin.report import build_report
from paracosm.app import Services, build_services
from paracosm.billing.plans import at_test_prices, load_catalogue
from paracosm.billing.sales import NotForSale
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.telegram.paytest import MARK, MAX_RECORDS, PaymentRecorder, findings

MAKER, FRIEND = 424_242_001, 555_000_111


def config_for(tmp_path: Path, env: str = "staging") -> Config:
    path = tmp_path / f"{env}.toml"
    path.write_text(f'env = "{env}"\n[access]\nmode = "allowlist"\nowner_telegram_id = {MAKER}\n')
    return load_config(path, home=tmp_path / "data")


def started(config: Config, clock: FakeClock, *, test: bool) -> Services:
    """A game as it is after a restart, with the payment test switched on or off."""
    first = build_services(config, clock)
    first.switches.set("payment_test", test)
    first.close()
    return build_services(config, clock)


@pytest.fixture
def svc(tmp_path: Path, clock: FakeClock) -> Iterator[Services]:
    services = started(config_for(tmp_path), clock, test=True)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, allow=[FRIEND], confirmed=[MAKER, FRIEND], plans=True)
    bench.tg.add_user(MAKER, "Ada Maker", username="ada_makes")
    bench.tg.add_user(FRIEND, "Bo Friend")
    bench.say(MAKER, MAKER, "/start")
    return bench


def pay(bench: Bench, user: int = MAKER, link: str | None = None) -> dict[str, Any]:
    query = bench.tg.pay(link or bench.link(user), user)
    bench.pump()
    return bench.tg.checkouts[query]


def last(bench: Bench) -> str:
    """The newest thing the payment test itself said: its messages are marked."""
    return [text for text in bench.tg.texts(MAKER) if text.startswith(MARK)][-1]


def asked(svc: Services) -> dict[str, str]:
    return dict((q, a) for q, a in findings(svc))


# -- the test mode itself ------------------------------------------------------------------------


def test_test_prices_put_everything_on_sale_for_one_star() -> None:
    real = load_catalogue()
    cheap = at_test_prices(real)
    assert {p.stars for p in cheap.plans.values()} == {1}
    assert {p.stars for p in cheap.products.values()} == {1}
    assert all(p.enabled for p in [*cheap.plans.values(), *cheap.products.values()])
    assert real.plans["resident"].stars == 250  # the real list is not touched
    assert cheap.plans["worldbuilder"].allowances == real.plans["worldbuilder"].allowances


def test_the_payment_test_is_chosen_at_start(tmp_path: Path, clock: FakeClock) -> None:
    config = config_for(tmp_path)
    off = started(config, clock, test=False)
    assert not off.sales.testing and off.catalogue.price("plan:resident") == 250
    off.switches.set("payment_test", True)  # switched on under a running game
    assert not off.sales.testing and off.catalogue.price("plan:resident") == 250
    off.close()
    on = build_services(config, clock)  # and in force after it starts again
    assert on.sales.testing and on.catalogue.price("plan:resident") == 1
    on.close()


def test_the_payment_test_never_runs_in_production(tmp_path: Path, clock: FakeClock) -> None:
    live = started(config_for(tmp_path, "production"), clock, test=True)
    try:
        assert not live.sales.testing
        assert live.catalogue.price("plan:resident") == 250
        assert not live.sales.open_for_business()
        checks = doctoring.Doctor(live).run()
        failed = [c for c in checks if c.status == doctoring.FAIL and c.name == "payment test"]
        assert failed and "paracosm paytest off" in failed[0].detail
        bench = make_bench(live, confirmed=[MAKER], plans=True)
        bench.tg.add_user(MAKER, "Ada")
        bench.say(MAKER, MAKER, "/paytest")
        assert "There is no payment test here" in bench.tg.texts(MAKER)[-1]
        assert bench.frontend.recorder is None  # and nothing is written down
    finally:
        live.close()


def test_during_the_test_the_doctor_says_so_and_does_not_fail(svc: Services) -> None:
    checks = doctoring.Doctor(svc).run()
    payments = [c for c in checks if c.name == "payments"]
    assert [c.status for c in payments] == [doctoring.WARN]
    assert "PAYMENT TEST" in payments[0].detail
    assert not [c for c in checks if c.status == doctoring.FAIL and "seller" in c.detail]


def test_during_the_test_only_the_maker_can_buy(bench: Bench) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/plans")
    card = bench.last(MAKER)
    assert "PAYMENT TEST" in card.text and "1 Star" in card.text
    assert any("Resident" in b["text"] for b in card.buttons())

    bench.say(FRIEND, FRIEND, "/plans")
    theirs = bench.last(FRIEND)
    assert "Paid plans are not open yet" in theirs.text and not theirs.buttons()

    friend = svc.identities.player_for("telegram", FRIEND)
    with pytest.raises(NotForSale):
        svc.sales.open_order(friend.id, "plan:resident", "telegram")
    # Even with an order written straight into the books, the friend is refused at the till.
    maker = svc.identities.player_for("telegram", MAKER)
    order = svc.sales.open_order(maker.id, "plan:resident", "telegram")
    with svc.db.tx() as conn:
        conn.execute("UPDATE orders SET player_id = ? WHERE id = ?", (friend.id, order.id))
    answer = svc.sales.check("telegram", FRIEND, order.payload, 1)
    assert not answer.ok and answer.key == "billing.closed"


def test_a_test_purchase_makes_no_founder_and_its_refund_is_not_held_against_the_buyer(
    bench: Bench,
) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    maker = svc.identities.player_for("telegram", MAKER)
    assert svc.sales.founder(maker.id) is None
    charge = svc.sales.payments(maker.id)[0].charge_id
    svc.sales.ask_refund(charge, "test")
    bench.pump()
    assert svc.sales.payment(charge).refunded_at is not None  # type: ignore[union-attr]
    assert svc.flags.get(maker.id, "refunds") is None


def test_a_plan_someone_has_still_renews_while_new_sales_are_stopped(
    tmp_path: Path, clock: FakeClock
) -> None:
    path = tmp_path / "open.toml"
    path.write_text('[access]\nmode = "open"\nowner_telegram_id = 999\n')
    svc = build_services(load_config(path, home=tmp_path / "open"), clock)
    try:
        svc.switches.set("payments_enabled", True)
        bench = make_bench(svc, confirmed=[FRIEND], plans=True)
        bench.tg.add_user(FRIEND, "Bo")
        bench.say(FRIEND, FRIEND, "/plans")
        bench.tap_label(FRIEND, FRIEND, "Resident")
        link = bench.link(FRIEND)
        assert pay(bench, FRIEND, link)["ok"]
        payload = bench.tg.invoices[link].payload

        for switch, value in (("sales_stopped", True), ("payments_enabled", False)):
            svc.switches.set(switch, value)
            renewal = svc.sales.check("telegram", FRIEND, payload, 250)
            assert renewal.ok, f"a renewal was refused with {switch} = {value}"
            # Somebody new is still told the shop is closed.
            bench.say(FRIEND, FRIEND, "/plans")
            assert "Worldbuilder" not in [b["text"] for b in bench.last(FRIEND).buttons()]
        wrong_price = svc.sales.check("telegram", FRIEND, payload, 1)
        assert not wrong_price.ok
    finally:
        svc.close()


def test_buying_a_smaller_plan_never_makes_a_pilots_game_smaller(bench: Bench) -> None:
    """The maker, like every pilot, plays with the pilot's plan while the doors are
    closed. The 1-Star plan the test leaves running must not take that away."""
    svc = bench.services
    maker = svc.identities.player_for("telegram", MAKER)
    before = svc.entitlements.standing(maker)
    assert before.plan is not None and before.plan.key == "worldbuilder"

    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]  # Resident, a smaller plan than the pilot's
    holding = svc.entitlements.standing(maker)
    assert holding.plan is not None and holding.plan.key == "worldbuilder"
    assert holding.source == "pilot" and holding.left("premium_turns") > 0

    order = svc.sales.open_order(maker.id, "plan:architect", "telegram")
    link = bench.frontend.stars.checkout(order, "Architect", "a bigger plan")
    svc.sales.set_link(order.id, link)
    assert pay(bench, link=link)["ok"]
    bigger = svc.entitlements.standing(maker)
    assert bigger.plan is not None and bigger.plan.key == "architect"  # a bigger one counts


# -- the five steps ------------------------------------------------------------------------------


def test_the_five_steps_from_the_first_tap_to_the_last(bench: Bench, clock: FakeClock) -> None:
    svc, tg = bench.services, bench.tg
    bench.say(MAKER, MAKER, "/paytest")
    assert "Step 1 of 5" in last(bench) and "Resident" in last(bench)
    first_link = bench.link(MAKER)
    assert tg.invoices[first_link].amount == 1 and tg.invoices[first_link].period

    # 1. A plan is bought.
    assert pay(bench)["ok"]
    assert "✓ Paid" in last(bench) and "Step 2 of 5" in last(bench)
    assert "is_first_recurring=true" in last(bench)
    assert 'subscription_expiration_date="&lt;date +30.0d&gt;"' in last(bench)

    # 2. The same checkout is paid again, and the stand-in takes it.
    assert pay(bench, link=first_link)["ok"]
    assert "Telegram TOOK a second payment" in last(bench) and "Step 3 of 5" in last(bench)

    # 3. The payment is given back, and then cannot be given back again.
    bench.pump()
    bench.tap_label(MAKER, MAKER, "Next")
    assert "Giving a payment back (refundStarPayment): accepted" in last(bench)
    assert "CHARGE_ALREADY_REFUNDED" in last(bench) and "(as the game expects)" in last(bench)
    assert "Step 4 of 5" in last(bench) and "Worldbuilder" in last(bench)

    # 4. A plan the bot stops, turns back on, and the maker then stops.
    second_link = bench.link(MAKER)
    assert second_link != first_link
    assert pay(bench)["ok"]
    assert "asked Telegram to stop that plan renewing" in last(bench)
    bench.pump()
    bench.tap_label(MAKER, MAKER, "Next")
    assert "Stopping a renewal from the bot (editUserStarSubscription): accepted" in last(bench)
    assert "Turning a stopped renewal back on from the bot: accepted" in last(bench)
    assert "stop it yourself" in last(bench)
    tg.subscription_event(MAKER, tg.invoices[second_link].payload, "canceled")
    bench.pump()
    bench.tap_label(MAKER, MAKER, "Next")
    assert "when the player cancels: yes (state: canceled)" in last(bench)
    assert "Step 5 of 5" in last(bench) and "chronicle" in last(bench)

    # 5. A one-off, given straight back; and one plan that is left running.
    bench.pump()
    assert pay(bench)["ok"]
    assert "Last one" in last(bench)
    bench.pump()
    assert pay(bench)["ok"]
    assert "That is all of it" in last(bench) and "paracosm report" in last(bench)

    found = asked(svc)
    assert found["Telegram asks before a first payment (pre-checkout)"].startswith("yes")
    assert found["A plan was left running, so its renewal will be seen"] == "yes"
    assert len(found) >= 11
    # What is left: one live 1-Star plan, and every other Star given back.
    maker = svc.identities.player_for("telegram", MAKER)
    live = svc.sales.subscriptions(maker.id, live=True)
    assert [(s.product, s.stars) for s in live] == [("plan:resident", 1)]
    kept = [c for c in tg.charges.values() if not c.refunded]
    assert len(kept) == 1 and kept[0].amount == 1
    assert svc.sales.founder(maker.id) is None


def test_a_checkout_telegram_will_not_take_twice_is_noted_as_such(bench: Bench) -> None:
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    bench.tap_label(MAKER, MAKER, "It would not let me")
    answer = asked(bench.services)["Paying one checkout a second time"]
    assert answer == "Telegram would not take one (0 pre-checkout question(s) seen)"
    assert "Step 3 of 5" in last(bench)


def test_a_refund_that_has_not_gone_through_is_waited_for_then_reported(bench: Bench) -> None:
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    bench.tg.fail_next("refundStarPayment", "server", times=5)
    bench.tap_label(MAKER, MAKER, "It would not let me")
    for _ in range(2):
        bench.tap_label(MAKER, MAKER, "Next")
        assert "has not gone through yet" in last(bench)
    bench.tap_label(MAKER, MAKER, "Next")
    answer = asked(bench.services)["Giving a payment back (refundStarPayment)"]
    assert answer.startswith("NOT confirmed after 3 looks")
    assert "Step 4 of 5" in last(bench)  # and the test goes on


def test_beginning_again_gives_back_a_plan_left_from_before(bench: Bench) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    bench.say(MAKER, MAKER, "/paytest")
    assert "giving it back now" in last(bench)
    bench.pump()
    maker = svc.identities.player_for("telegram", MAKER)
    assert svc.sales.subscriptions(maker.id, live=True) == []
    assert all(c.refunded for c in bench.tg.charges.values())
    running = next(iter(bench.tg.star_subscriptions.values()))
    assert running["canceled"] is True  # and it will not charge again
    bench.say(MAKER, MAKER, "/paytest")
    assert "Step 1 of 5" in last(bench)


def test_only_the_maker_can_run_the_test_and_its_buttons_die_with_it(bench: Bench) -> None:
    bench.say(FRIEND, FRIEND, "/paytest")
    assert not any("Step 1" in text for text in bench.tg.texts(FRIEND))
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    bench.services.db.kv_set("paytest:state", "{}")  # as after `paytest off` and a restart
    bench.tap_label(MAKER, MAKER, "It took a second payment")
    assert "not running" in last(bench)


def test_a_fault_in_the_test_never_costs_a_payment(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/paytest")
    test = bench.frontend.paytest
    assert test is not None

    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the test itself fell over")

    monkeypatch.setattr(test, "paid", broken)
    monkeypatch.setattr(bench.frontend.recorder, "update", broken)
    assert pay(bench)["ok"]
    maker = svc.identities.player_for("telegram", MAKER)
    assert [s.product for s in svc.sales.subscriptions(maker.id, live=True)] == ["plan:resident"]
    assert svc.events.count("turn.failed") >= 1  # said, not swallowed in silence
    assert bench.tg.pending_updates() == 0


# -- what is written down ------------------------------------------------------------------------


def test_what_is_written_down_has_shapes_and_amounts_and_nobody_in_it(bench: Bench) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    bench.tap_label(MAKER, MAKER, "It would not let me")
    bench.pump()
    bench.frontend.stars.reconcile()

    recorder = PaymentRecorder(svc)
    records = recorder.records()
    names = {(r["kind"], r["name"]) for r in records}
    assert ("update", "pre_checkout_query") in names
    assert ("update", "successful_payment") in names
    assert ("update", "refunded_payment") in names
    assert {("call", "createInvoiceLink"), ("call", "answerPreCheckoutQuery"),
            ("call", "refundStarPayment"), ("call", "getStarTransactions")} <= names  # fmt: skip

    everything = "\n".join(p.read_text() for p in sorted(recorder.folder.glob("*.json")))
    charge = next(iter(bench.tg.charges))
    for personal in (str(MAKER), "Ada", "ada_makes", charge, "pcq1"):
        assert personal not in everything, personal
    paid = next(r for r in records if r["name"] == "successful_payment")["shape"]["message"]
    assert paid["successful_payment"]["total_amount"] == 1
    assert paid["successful_payment"]["currency"] == "XTR"
    assert paid["successful_payment"]["is_first_recurring"] is True
    assert paid["successful_payment"]["invoice_payload"] == "p1:<order A>:plan:resident"
    link = next(r for r in records if r["name"] == "createInvoiceLink")["params"]
    assert link["payload"] == "p1:<order A>:plan:resident"
    assert link["subscription_period"] == "30 days"
    assert paid["from"]["id"] == "<number>" and paid["from"]["first_name"] == "<text>"
    # One charge has one name wherever it appears, so its story can be followed.
    alias = paid["successful_payment"]["telegram_payment_charge_id"]
    assert alias == "<charge A>"
    refund = next(r for r in records if r["name"] == "refundStarPayment")
    assert refund["params"]["telegram_payment_charge_id"] == alias
    listed = next(r for r in records if r["name"] == "getStarTransactions")["result"]
    assert listed["transactions"][0]["id"] == alias
    assert listed["transactions"][0]["source"]["transaction_type"] == "invoice_payment"


def test_an_update_of_a_kind_nobody_has_named_is_written_down_during_the_test(
    bench: Bench,
) -> None:
    bench.tg.push_update({"star_subscription_changed": {"user": {"id": MAKER}, "state": "x"}})
    bench.tg.push_update({"edited_message": {"text": "nothing to do with money"}})
    bench.pump()
    records = PaymentRecorder(bench.services).records()
    assert [r["name"] for r in records] == ["unknown-star_subscription_changed"]
    assert records[0]["shape"] == {"user": {"id": "<number>"}, "state": "x"}


def test_what_is_written_down_stops_at_a_limit(svc: Services) -> None:
    recorder = PaymentRecorder(svc)
    svc.db.kv_set("paytest:records", str(MAX_RECORDS - 1))
    for _ in range(3):
        recorder.update({"pre_checkout_query": {"id": "q", "total_amount": 1}})
    assert len(list(recorder.folder.glob("*.json"))) == 1


def test_the_report_carries_the_findings_and_the_shapes_and_no_ids(bench: Bench) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/paytest")
    assert pay(bench)["ok"]
    report = build_report(svc, bot_call=lambda method, params: bench.tg.call(method, params))
    assert "Payment test: ON (every price is 1 Star)" in report
    assert "A plan's first payment says: total_amount=1" in report
    assert "update successful_payment" in report and "<charge A>" in report
    for personal in (str(MAKER), "Ada", next(iter(bench.tg.charges))):
        assert personal not in report


# -- switching it ------------------------------------------------------------------------------


def test_the_command_line_switches_the_test_and_says_what_was_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = config_for(tmp_path)
    args = ["--config", str(tmp_path / "staging.toml"), "--home", str(config.home)]
    assert main([*args, "paytest", "on"]) == 0
    assert "every price is 1 Star" in capsys.readouterr().out
    assert main([*args, "paytest"]) == 0
    out = capsys.readouterr().out
    assert "The payment test is ON" in out and "Nothing has been found yet" in out
    assert main([*args, "paytest", "export"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert main([*args, "paytest", "off"]) == 0
    assert main([*args, "paytest"]) == 0
    assert "The payment test is off" in capsys.readouterr().out


def test_the_command_line_refuses_the_test_in_production_or_with_no_owner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_for(tmp_path, "production")
    args = ["--config", str(tmp_path / "production.toml"), "--home", str(tmp_path / "data")]
    assert main([*args, "paytest", "on"]) == 2
    assert "does not run in production" in capsys.readouterr().err
    nobody = tmp_path / "nobody.toml"
    nobody.write_text('env = "staging"\n')
    assert main(["--config", str(nobody), "--home", str(tmp_path / "n"), "paytest", "on"]) == 2
    assert "no owner" in capsys.readouterr().err


def test_the_switch_survives_a_restart_and_prices_follow_it(
    tmp_path: Path, clock: FakeClock
) -> None:
    config = replace(config_for(tmp_path))
    on = started(config, clock, test=True)
    assert on.catalogue.price("chronicle") == 1 and on.catalogue.on_sale_now("walk")
    on.switches.set("payment_test", False)
    on.close()
    off = build_services(config, clock)
    assert off.catalogue.price("chronicle") == 100 and not off.sales.testing
    off.close()
