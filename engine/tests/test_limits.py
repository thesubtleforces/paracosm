"""Limits that fail safe: how fast a player may act, how many newcomers a day, and what the
game does on its own when the money runs short."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace

import pytest

from helpers import Bench, make_bench
from paracosm.admin.alarms import Alarms
from paracosm.admin.watchdog import heartbeat_age, ping_if_alive, sd_notify
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config
from paracosm.core.scheduler import Scheduler
from paracosm.ids import new_id
from paracosm.safety.limits import Admissions, RateLimiter

ALICE, BOB, CARA, OWNER = 111, 222, 333, 999


# -- how fast one player may act -----------------------------------------------------------------


def test_more_than_the_limit_in_a_minute_is_refused_and_a_minute_later_is_fine(
    clock: FakeClock,
) -> None:
    limiter = RateLimiter(clock, per_minute=3)
    assert [limiter.allow("pl_a") for _ in range(4)] == [True, True, True, False]
    assert limiter.allow("pl_b")  # one player's flood is not another's
    clock.advance(30)
    assert not limiter.allow("pl_a")
    clock.advance(31)  # the first three have aged out
    assert limiter.allow("pl_a")


def test_a_flood_of_taps_is_dropped_not_queued(services: Services) -> None:
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE])
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)
    for _ in range(40):
        bench.tg.user_says(ALICE, ALICE, "look")
    bench.pump()
    looks = [m for m in bench.tg.bot_messages(ALICE) if "the lighthouse stands over you" in m.text]
    assert len(looks) <= 20  # at most the limit were answered: the rest never reached the table
    assert any("Give the story a breath" in m.text for m in bench.tg.bot_messages(ALICE))
    services.clock.advance(61)  # type: ignore[attr-defined]
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1  # and then play simply carries on


# -- the waitlist ---------------------------------------------------------------------------------


def test_newcomers_are_seated_in_order_until_the_days_places_are_gone(
    services: Services, clock: FakeClock
) -> None:
    line = Admissions(services.db, clock, per_day=2)
    a, b, c, d = (new_id("pl") for _ in range(4))
    assert line.request(a) == 0 and line.request(b) == 0  # two places today
    clock.advance(1)
    # Both ask in the same instant: the order is still who asked first.
    assert line.request(c) == 1 and line.request(d) == 2
    assert line.request(c) == 1  # asking again does not lose your place
    assert line.admitted(a) and not line.admitted(c) and line.waiting() == 2
    assert line.admit_waiting() == []  # no places until tomorrow
    clock.advance(86_400)
    assert line.admit_waiting() == [c, d] and line.to_notify() == [c, d]
    line.mark_notified(c)
    assert line.to_notify() == [d] and line.position(d) == 0
    # Someone who was playing before the doors opened takes nobody's place.
    veteran = new_id("pl")
    line.admit(veteran, counts=False)
    assert line.admitted(veteran) and line.places_left() == 0 and veteran not in line.to_notify()
    assert line.admit_waiting(room=False) == []


@pytest.fixture
def open_doors(config: Config, clock: FakeClock) -> Iterator[Services]:
    raw = {"limits": {"new_players_per_day": 1}}
    svc = build_services(
        replace(config, access_mode="open", owner_telegram_id=OWNER, raw=raw), clock
    )
    yield svc
    svc.close()


def test_when_the_doors_are_open_but_full_a_stranger_gets_a_place_in_line(
    open_doors: Services,
) -> None:
    bench = make_bench(open_doors)
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara")):
        bench.tg.add_user(user, name)
    bench.say(ALICE, ALICE, "/start")
    assert "Choose a story to begin." in bench.last(ALICE).text  # today's one place
    bench.say(BOB, BOB, "/start")
    assert "You are number 1 in line" in bench.last(BOB).text
    bench.say(CARA, CARA, "/start")
    assert "You are number 2 in line" in bench.last(CARA).text
    assert open_doors.events.count("access.waitlisted") == 2

    open_doors.clock.advance(86_400 + 1)  # type: ignore[attr-defined]
    assert open_doors.admissions.admit_waiting() != []
    assert bench.frontend.notify_seated() == 1
    assert bench.last(BOB).text == "Your seat at the table is ready. Send /start to begin."
    assert "number 2 in line" in bench.last(CARA).text  # Cara has heard nothing new yet
    bench.say(BOB, BOB, "/start")
    assert "Choose a story to begin." in bench.last(BOB).text
    assert bench.frontend.notify_seated() == 0  # told once


def test_people_who_were_playing_before_the_doors_opened_never_wait(open_doors: Services) -> None:
    bench = make_bench(open_doors, allow=[BOB], confirmed=[CARA])
    for user in (ALICE, BOB, CARA):
        bench.tg.add_user(user, str(user))
    bench.say(ALICE, ALICE, "/start")  # takes the day's one place
    bench.say(BOB, BOB, "/start")  # was on the pilot's list
    bench.say(CARA, CARA, "/start")  # had already begun a story once
    for user in (BOB, CARA):
        assert "Choose a story to begin." in bench.last(user).text
    assert open_doors.admissions.waiting() == 0


def test_a_paused_free_play_budget_holds_new_stories_and_spares_those_under_way(
    services: Services,
) -> None:
    bench = make_bench(services, allow=[ALICE, BOB], confirmed=[ALICE, BOB])
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(BOB, "Bob")
    bench.say(ALICE, ALICE, "/start")
    bench.tap(ALICE, ALICE, 0)  # Alice is mid-story
    services.switches.set("free_play_paused", True, reason="test")

    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1  # her story carries on
    bench.say(BOB, BOB, "/start")
    bench.tap(BOB, BOB, 0)
    assert "new stories are resting. Please try again tomorrow" in bench.last(BOB).text
    assert bench.state_or_none(BOB) is None
    bench.say(BOB, BOB, "/build a lighthouse at the edge of a desert of glass")
    assert "new stories are resting" in bench.last(BOB).text
    bench.engine.is_paying = lambda player: True  # a paying player is not held
    bench.say(BOB, BOB, "/start")
    bench.tap(BOB, BOB, 0)
    assert bench.state(BOB).title == "The Drowned Light"


# -- alarms that act on their own ----------------------------------------------------------------


def test_a_spent_free_play_budget_pauses_new_stories_and_resumes_by_itself(
    services: Services, clock: FakeClock
) -> None:
    told: list[str] = []
    alarms = Alarms(services, told.append)
    assert alarms.check() == []
    services.ledger.record(budget="free_play", kind="llm", cost_usd=50.0)
    assert alarms.check() == ["free_play_paused"]
    assert services.switches.get("free_play_paused") and "free-play budget is spent" in told[0]
    assert alarms.check() == []  # raised once, not on every check

    clock.advance(31 * 86_400)  # the rolling month moves on and the line has room again
    assert alarms.check() == ["free_play_resumed"]
    assert not services.switches.get("free_play_paused")


def test_an_alarm_never_lifts_a_pause_the_maker_set(services: Services) -> None:
    alarms = Alarms(services)
    services.switches.set("free_play_paused", True, reason="the maker is away", by="owner")
    assert alarms.check() == [] and services.switches.get("free_play_paused")


def test_the_maker_is_told_once_at_each_seed_threshold_and_about_late_answers(
    services: Services, clock: FakeClock
) -> None:
    told: list[str] = []
    alarms = Alarms(services, told.append)
    services.ledger.record(budget="bakeoff", kind="llm", cost_usd=4.5)  # of $8
    assert (
        alarms.check() == ["budget_threshold"]
        and "bakeoff line of the seed budget is at 56%" in told[0]
    )
    assert alarms.check() == []
    services.ledger.record(budget="bakeoff", kind="llm", cost_usd=2.0)
    assert alarms.check() == ["budget_threshold"]  # 80% now

    item = services.desk.open("payment", player_id=new_id("pl"), table_id=new_id("tb"),
                              text="charged twice")  # fmt: skip
    clock.advance(49 * 3600)
    assert alarms.check() == ["desk_overdue"] and item.id in told[-1]
    assert alarms.check() == []
    assert services.events.count("alarm.raised") == 3


# -- the timed chores ----------------------------------------------------------------------------


def test_chores_run_on_their_own_intervals_and_one_failing_stops_nothing(
    services: Services, clock: FakeClock
) -> None:
    ran: list[str] = []
    chores = Scheduler(clock, services.events)
    chores.every(60, "quick", lambda: ran.append("quick"))
    chores.every(300, "slow", lambda: ran.append("slow"))
    chores.every(60, "broken", lambda: 1 / 0)
    assert chores.tick() == ["quick", "slow"]  # everything is due at the start
    assert chores.tick() == []  # and not again until its time
    clock.advance(61)
    assert chores.tick() == ["quick"]
    clock.advance(300)
    assert chores.tick() == ["quick", "slow"]
    failures = services.events.recent("alarm.raised")
    assert len(failures) == 3 and failures[0]["props"]["chore"] == "broken"
    assert "ZeroDivisionError" in failures[0]["props"]["error"]

    stop = threading.Event()
    stop.set()
    chores.run(stop)  # returns at once when told to stop


def test_the_watchdog_is_fed_only_while_the_poll_loop_is_alive(
    services: Services, clock: FakeClock, tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket

    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    assert sd_notify("READY=1") is False  # not under systemd: nothing to tell
    assert heartbeat_age(services.db, clock) is None and not ping_if_alive(services.db, clock)

    path = f"{tmp_path}/notify.sock"
    server = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    server.bind(path)
    server.settimeout(2)
    monkeypatch.setenv("NOTIFY_SOCKET", path)
    try:
        services.db.kv_set("telegram:last_poll", repr(clock.now()))
        clock.advance(30)
        assert heartbeat_age(services.db, clock) == pytest.approx(30)
        assert ping_if_alive(services.db, clock) and server.recv(64) == b"WATCHDOG=1"
        clock.advance(300)  # the loop has stopped asking for updates: stuck
        assert not ping_if_alive(services.db, clock)  # so systemd hears nothing, and restarts it
    finally:
        server.close()


def test_the_running_bot_s_chores_are_assembled_from_real_parts(services: Services) -> None:
    from paracosm.admin.cli import build_chores

    bench: Bench = make_bench(services)
    chores = build_chores(services, bench.frontend, bench.poller)
    names = [
        "watchdog", "health", "seat people from the line", "alarms", "sweep",
        "plans: reminders and endings", "check the books against Telegram",
        "the morning digest", "reminders of a story left waiting",
    ]  # fmt: skip
    assert [c.name for c in chores.chores] == names
    assert set(chores.tick()) == set(names)
    # The health chore leaves its report beside the data, for a monitor to read.
    import json

    report = json.loads((services.config.home / "health.json").read_text())
    assert report["ok"] is False and "never polled" in report["problems"][0]


def test_people_who_ask_for_a_seat_in_the_same_instant_do_not_wait_while_there_is_room(
    services: Services,
) -> None:
    """The app answers many people at once. Asking for a seat is one step, so that each
    of them sees the ones before and none is put in line while the day has seats left."""

    doors = Admissions(services.db, services.clock, per_day=50)
    places: dict[str, int] = {}
    barrier = threading.Barrier(12)

    def ask(name: str) -> None:
        barrier.wait()
        places[name] = doors.request(name)

    threads = [threading.Thread(target=ask, args=(f"pl_{n:016d}",)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert sorted(places.values()) == [0] * 12 and doors.waiting() == 0

    # With three seats left in the day, three are seated and the rest are in order behind.
    few = Admissions(services.db, services.clock, per_day=15)
    later: dict[str, int] = {}
    barrier = threading.Barrier(8)

    def ask_late(name: str) -> None:
        barrier.wait()
        later[name] = few.request(name)

    threads = [threading.Thread(target=ask_late, args=(f"pl_late{n:012d}",)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert sorted(later.values()) == [0, 0, 0, 1, 2, 3, 4, 5]
