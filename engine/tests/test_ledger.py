"""The cost ledger: append-only, replay-safe, and a line that stops at its limit."""

from __future__ import annotations

import sqlite3

import pytest

from paracosm.clock import FakeClock
from paracosm.llm.costs import BudgetExceeded, Ledger, Price, Usage, cost_of
from paracosm.store.db import MainDB


def test_cost_arithmetic() -> None:
    price = Price(input=0.10, output=0.50, cached_input=0.01)
    usage = Usage(tokens_in=1_000_000, tokens_out=2_000_000, tokens_cached=10_000_000)
    assert cost_of(price, usage) == pytest.approx(0.10 + 1.00 + 0.10)
    # Without explicit cache prices, a read is a tenth of input and a write 1.25 times it.
    bare = Price(input=2.0, output=10.0)
    assert cost_of(bare, Usage(tokens_cached=1_000_000)) == pytest.approx(0.20)
    assert cost_of(bare, Usage(tokens_cache_write=1_000_000)) == pytest.approx(2.50)


def test_a_line_stops_spending_at_its_limit(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"bakeoff": 1.00}, clock)
    spent = 0.0
    calls = 0
    while True:
        try:
            ledger.check("bakeoff", about_to_spend=0.30)
        except BudgetExceeded as stop:
            assert stop.budget == "bakeoff" and stop.limit == 1.00
            break
        ledger.record(budget="bakeoff", kind="llm", cost_usd=0.30)
        spent += 0.30
        calls += 1
        assert calls < 10, "the line never stopped"
    assert calls == 3 and spent == pytest.approx(0.90)
    assert ledger.spent("bakeoff") <= 1.00
    with pytest.raises(BudgetExceeded):
        ledger.check("bakeoff", about_to_spend=0.30)
    ledger.check("bakeoff", about_to_spend=0.05)  # a call that still fits is allowed
    ledger.check("no_such_limit", about_to_spend=1_000.0)  # lines without a limit pass


def test_the_ledger_is_append_only(db: MainDB, clock: FakeClock) -> None:
    Ledger(db, {}, clock).record(budget="pilot", kind="llm", cost_usd=0.02)
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE usage_ledger SET cost_usd = 0")
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM usage_ledger")
    assert db.scalar("SELECT COUNT(*) FROM usage_ledger") == 1


def test_a_replayed_row_is_charged_once(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"pilot": 25.0}, clock)
    ledger.record(budget="pilot", kind="llm", cost_usd=0.02, idem="tn_x:narrator")
    ledger.record(budget="pilot", kind="llm", cost_usd=0.02, idem="tn_x:narrator")
    assert ledger.spent("pilot") == pytest.approx(0.02)
    with pytest.raises(ValueError):
        ledger.record(budget="pilot", kind="llm", cost_usd=-1.0)


def test_alert_thresholds_are_reported_once_each(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"nightly": 10.0}, clock)
    assert ledger.record(budget="nightly", kind="llm", cost_usd=4.0) == []
    assert ledger.record(budget="nightly", kind="llm", cost_usd=1.5) == [0.5]
    assert ledger.record(budget="nightly", kind="llm", cost_usd=1.0) == []
    assert ledger.record(budget="nightly", kind="llm", cost_usd=3.5) == [0.8, 1.0]
    assert ledger.record(budget="nightly", kind="llm", cost_usd=1.0) == []


def test_seed_lines_are_one_time_and_free_play_rolls(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"pilot": 25.0, "free_play": 50.0}, clock)
    ledger.record(budget="pilot", kind="llm", cost_usd=5.0)
    ledger.record(budget="free_play", kind="llm", cost_usd=7.0)
    clock.advance(31 * 86_400)
    assert ledger.spent("pilot") == pytest.approx(5.0)
    assert ledger.spent("free_play") == pytest.approx(0.0)
    assert ledger.line("pilot").window_days is None
    assert ledger.line("free_play").window_days == 30
    # What the owner added for one piece of work is counted once and for all, as the seed is.
    assert ledger.line("ad_hoc").window_days is None


def test_bundled_credit_is_shown_apart_from_cash(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"prompt_tuning": 15.0}, clock)
    ledger.record(budget="prompt_tuning", kind="llm", cost_usd=2.0)
    ledger.record(budget="prompt_tuning", kind="llm", cost_usd=3.0, bundled=True)
    line = ledger.line("prompt_tuning")
    assert (line.spent, line.bundled, line.remaining) == (2.0, 3.0, 10.0)
    total = ledger.seed_total()
    assert total.spent == pytest.approx(2.0) and total.bundled == pytest.approx(3.0)


def test_an_entry_made_by_hand_is_taken_back_by_another_and_never_rewritten(
    db: MainDB, clock: FakeClock
) -> None:
    ledger = Ledger(db, {"media_tests": 12.00}, clock)
    ledger.record(budget="media_tests", kind="manual", cost_usd=3.68, note="entered twice")
    ledger.record(budget="media_tests", kind="manual", cost_usd=3.68, note="the same again")
    back = ledger.record(budget="media_tests", kind="manual", cost_usd=-3.68, note="taken back")
    assert back == []
    assert ledger.spent("media_tests") == pytest.approx(3.68)
    # All three rows are still there: the slip and its correction can both be read.
    assert db.scalar("SELECT COUNT(*) FROM usage_ledger WHERE budget = 'media_tests'") == 3


def test_no_more_is_taken_back_than_was_entered_by_hand(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"media_tests": 12.00}, clock)
    ledger.record(budget="media_tests", kind="llm", cost_usd=5.00)
    ledger.record(budget="media_tests", kind="manual", cost_usd=1.00)
    with pytest.raises(ValueError):
        ledger.record(budget="media_tests", kind="manual", cost_usd=-1.50)
    assert ledger.spent("media_tests") == pytest.approx(6.00)


def test_what_the_game_spends_is_never_below_nought(db: MainDB, clock: FakeClock) -> None:
    ledger = Ledger(db, {"media_tests": 12.00}, clock)
    ledger.record(budget="media_tests", kind="manual", cost_usd=2.00)
    for kind in ("llm", "image", "walk"):
        with pytest.raises(ValueError):
            ledger.record(budget="media_tests", kind=kind, cost_usd=-0.01)
    assert ledger.spent("media_tests") == pytest.approx(2.00)
