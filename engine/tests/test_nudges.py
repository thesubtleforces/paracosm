"""Reminders of a story left waiting: asked for, rare, and never past their limits."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from helpers import Bench, make_bench
from paracosm.admin import stats
from paracosm.app import Services
from paracosm.clock import FakeClock
from paracosm.core.guard import QUIET_UNTIL
from paracosm.game.demo import DEMO_ID
from paracosm.llm.base import FakeLLM
from test_party import GROUP, begin, press, scene, table_library

ALICE, BOB = 111, 222
DAY = 86_400.0


@pytest.fixture
def bench(services: Services) -> Bench:
    bench = make_bench(services, allow=[ALICE, BOB, GROUP], confirmed=[ALICE, BOB])
    for user, name in ((ALICE, "Alice"), (BOB, "Bob")):
        bench.tg.add_user(user, name)
    return bench


def leave_a_story(bench: Bench, user: int = ALICE, turns: int = 2) -> None:
    bench.say(user, user, "/start")
    bench.tap_label(user, user, "The Drowned Light")
    for _ in range(turns):
        bench.tap(user, user, 0)


def ask_for_reminders(bench: Bench, user: int = ALICE) -> None:
    bench.say(user, user, "/me")
    bench.tap_label(user, user, "Remind me when a story waits")


def days_pass(bench: Bench, clock: FakeClock, days: float) -> int:
    """Let time pass, a day at a time, with the hourly chore running. Returns how many
    reminders were queued."""
    queued = 0
    hour = datetime.fromtimestamp(clock.now(), tz=UTC).hour
    if hour < 17:
        clock.advance((18 - hour) * 3600)  # the hour reminders go out, on the same day
        days = days - 1 if days >= 1 else days
        queued += bench.engine.nudges.sweep()
        bench.pump()
    for _ in range(int(days)):
        clock.advance(DAY)
        queued += bench.engine.nudges.sweep()
        bench.pump()
    return queued


def reminders(bench: Bench, user: int = ALICE) -> list[str]:
    return [t for t in bench.tg.texts(user) if t.startswith("🕯")]


def calls(bench: Bench) -> int:
    model = bench.engine.models.models["fake"]
    assert isinstance(model, FakeLLM)
    return len(model.calls)


# -- asked for -----------------------------------------------------------------------------------


def test_the_game_never_writes_first_to_someone_who_did_not_ask(
    bench: Bench, clock: FakeClock
) -> None:
    leave_a_story(bench)
    assert days_pass(bench, clock, 30) == 0 and reminders(bench) == []
    bench.say(ALICE, ALICE, "/me")
    assert "Reminders are off: I never write first." in bench.last(ALICE).text


def test_a_story_left_five_days_is_mentioned_once_and_one_tap_returns_to_it(
    bench: Bench, clock: FakeClock
) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    assert "once in a while" in bench.last(ALICE).text
    before, spent = bench.state(ALICE), calls(bench)
    assert days_pass(bench, clock, 4) == 0 and reminders(bench) == []  # not yet
    assert days_pass(bench, clock, 2) == 1
    (said,) = reminders(bench)
    stood = f"Chapter {before.chapter + 1} of 3"
    assert said.startswith(f"🕯 The Drowned Light is as you left it. I kept a light on.\n{stood}")
    card = bench.last(ALICE)
    assert [b["text"] for b in card.buttons()] == ["▶️ Come back to it", "🔕 No more reminders"]
    # It is one of the game's own lines: no model was asked, and nothing in the story moved.
    assert calls(bench) == spent and bench.state(ALICE) == before
    bench.tap(ALICE, ALICE, 0)
    assert "Back to The Drowned Light." in bench.scenes(ALICE)[-1].text
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == before.turn + 1


def test_reminders_go_out_at_their_hour_and_once_a_day(bench: Bench, clock: FakeClock) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    clock.advance(6 * DAY)
    now = datetime.fromtimestamp(clock.now(), tz=UTC)
    clock.advance(((9 - now.hour) % 24) * 3600)  # nine in the morning, UTC: too early
    assert bench.engine.nudges.sweep() == 0
    clock.advance(8 * 3600)  # five in the afternoon
    assert bench.engine.nudges.sweep() == 1
    bench.pump()
    assert bench.engine.nudges.sweep() == 0  # and not again today
    clock.advance(3600)
    assert bench.engine.nudges.sweep() == 0 and len(reminders(bench)) == 1


# -- rare ----------------------------------------------------------------------------------------


def test_three_reminders_five_days_apart_and_then_silence(bench: Bench, clock: FakeClock) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    assert days_pass(bench, clock, 6) == 1
    assert days_pass(bench, clock, 4) == 0  # not again inside five days
    assert days_pass(bench, clock, 2) == 1
    assert days_pass(bench, clock, 6) == 1
    said = reminders(bench)
    assert [line.split("\n")[0] for line in said] == [
        "🕯 The Drowned Light is as you left it. I kept a light on.",
        "🕯 The Drowned Light is still waiting, just where you stopped.",
        "🕯 The Drowned Light stays on your shelf for whenever you want it. "
        "I will not mention it again.",
    ]
    assert days_pass(bench, clock, 60) == 0 and len(reminders(bench)) == 3
    # A reminder is not the player's own visit: the numbers do not count it as one.
    found = stats.gather(bench.services, 30, {DEMO_ID})
    assert found["players"]["active"] == 0

    # When the player comes back by themselves and leaves again, the count starts over.
    bench.tap_label(ALICE, ALICE, "Come back to it")
    bench.tap(ALICE, ALICE, 0)
    assert days_pass(bench, clock, 6) == 1
    assert reminders(bench)[-1].startswith("🕯 The Drowned Light is as you left it.")


def test_no_more_reminders_means_no_more(bench: Bench, clock: FakeClock) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    assert days_pass(bench, clock, 6) == 1
    bench.tap_label(ALICE, ALICE, "No more reminders")
    assert bench.last(ALICE).text == "No more reminders."
    assert days_pass(bench, clock, 40) == 0 and len(reminders(bench)) == 1


# -- never ---------------------------------------------------------------------------------------


def test_nothing_is_said_when_there_is_no_unfinished_story(bench: Bench, clock: FakeClock) -> None:
    leave_a_story(bench, turns=0)
    ask_for_reminders(bench)
    for _ in range(60):
        if bench.state_or_none(ALICE) is None:
            break
        told = bench.scenes(ALICE)[-1]
        data = next(b["callback_data"] for b in told.buttons() if b["text"][:1].isdigit())
        bench.tg.user_taps(ALICE, ALICE, told.message_id, data)
        bench.pump()
    assert bench.state_or_none(ALICE) is None
    messages = len(bench.tg.bot_messages(ALICE))
    assert days_pass(bench, clock, 12) == 0  # and the table was not even woken
    assert reminders(bench) == [] and len(bench.tg.bot_messages(ALICE)) == messages
    # Nothing was said, so nothing was counted against the three.
    player = bench.services.identities.find_player("telegram", ALICE)
    assert player is not None and bench.services.flags.get(player.id, "nudge_count") is None


def test_a_story_put_aside_with_new_is_the_one_spoken_of(bench: Bench, clock: FakeClock) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    bench.say(ALICE, ALICE, "/new")
    assert days_pass(bench, clock, 6) == 1
    assert reminders(bench)[0].startswith("🕯 The Drowned Light is as you left it.")
    bench.tap_label(ALICE, ALICE, "Come back to it")
    assert bench.state(ALICE).turn == 2


@pytest.mark.parametrize("why", ["a hard moment", "a closed account", "maintenance"])
def test_never_beside_a_hard_moment_to_a_closed_account_or_in_maintenance(
    bench: Bench, clock: FakeClock, why: str
) -> None:
    leave_a_story(bench)
    ask_for_reminders(bench)
    svc = bench.services
    player = svc.identities.find_player("telegram", ALICE)
    assert player is not None
    if why == "a hard moment":
        svc.flags.set(player.id, QUIET_UNTIL, f"{clock.now() + 400 * DAY:.0f}")
    elif why == "a closed account":
        svc.identities.set_status(player.id, "restricted")
    else:
        svc.switches.set("maintenance", True)
    assert days_pass(bench, clock, 20) == 0 and reminders(bench) == []


def test_a_table_is_never_reminded(services: Services, clock: FakeClock) -> None:
    bench = make_bench(services, allow=[GROUP, ALICE], worlds=table_library())
    for user, name in ((ALICE, "Alice"), (BOB, "Bob")):
        bench.tg.add_user(user, name)
    bench.tg.add_group(GROUP, "The Table")
    begin(bench, BOB)
    press(bench, ALICE, [b for b in scene(bench).buttons() if b["text"][:1].isdigit()][0]["text"])
    bench.say(ALICE, ALICE, "/start")  # Alice has met the game in her own chat too
    ask_for_reminders(bench)
    assert days_pass(bench, clock, 30) == 0
    assert reminders(bench, GROUP) == [] and reminders(bench) == []
