"""The Daily: one go each at the day's chapter, and how everyone's go ended."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.admin import stats
from paracosm.admin.cli import main
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.models import load_state
from paracosm.game.pacing import finale_room
from paracosm.game.planner import turn_budget
from paracosm.game.spine import Spine
from paracosm.game.worlds import World
from paracosm.tools import dailytool

ALICE, BOB, CARA, DAN, EVE, FAY, MAKER = 111, 222, 333, 444, 555, 666, 999
GROUP = -100_321
DAY = 86_400.0
SERIAL = "The Lamp Road"


def config_at(tmp_path: Path, home: Path) -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = {MAKER}\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    services = build_services(config_at(tmp_path, home), clock)
    yield services
    services.close()


def chapter(title: str) -> tuple[World, Spine]:
    """A chapter of one act, with the demonstration story's two endings."""
    world = demo_world(f"daily-{title.lower().replace(' ', '-')}", title)
    spine = demo_spine()
    spine.chapters = spine.chapters[:1]
    return world, spine


def approve(svc: Services, *titles: str) -> list[int]:
    ids = []
    for title in titles:
        entry_id = svc.daily.add(SERIAL, *chapter(title))
        svc.daily.set_status(entry_id, "approved")
        ids.append(entry_id)
    return ids


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, confirmed=[ALICE, BOB, CARA, DAN, EVE, FAY], plans=True)
    names = ("Alice", "Bob", "Cara", "Dan", "Eve", "Fay", "The Maker")
    for user, name in zip((ALICE, BOB, CARA, DAN, EVE, FAY, MAKER), names, strict=True):
        bench.tg.add_user(user, name)
    svc.switches.set("daily", True)
    return bench


def move(bench: Bench, user: int, mercy: bool = False) -> None:
    """Make one move under the newest scene. ``mercy`` takes the choice that spares the
    keeper when it is offered, which leads to the other ending."""
    told = bench.scenes(user)[-1]
    numbered = [b for b in told.buttons() if b["text"][:1].isdigit()]
    kind = next((b for b in numbered if "Settle the matter" in b["text"]), None) if mercy else None
    bench.tg.user_taps(user, user, told.message_id, (kind or numbered[0])["callback_data"])
    bench.pump()


def play_today(bench: Bench, user: int, mercy: bool = False) -> None:
    bench.say(user, user, "/daily")
    for _ in range(12):
        if bench.state_or_none(user) is None:
            return
        move(bench, user, mercy)
    raise AssertionError("today's chapter did not end inside its turns")


def daily_turns(bench: Bench, user: int = ALICE) -> int:
    """The most turns the day's chapter may take: its chapter's own, and its finale's."""
    with bench.store(user) as store:
        campaign = store.campaign()
        assert campaign is not None
        return turn_budget("daily") + finale_room(load_state(campaign.state))


def tally(bench: Bench, user: int) -> str:
    return next(
        t for t in reversed(bench.tg.texts(user)) if t.startswith("🗓") and "You reached" in t
    )


def pid(bench: Bench, user: int) -> str:
    player = bench.services.identities.find_player("telegram", user)
    assert player is not None
    return player.id


# -- closed until there is something to open ------------------------------------------------------


def test_the_daily_has_not_begun_until_it_is_switched_on_and_a_chapter_is_approved(
    bench: Bench,
) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/daily")
    assert bench.last(ALICE).text.startswith("The Daily has not begun yet.")
    draft = svc.daily.add(SERIAL, *chapter("The First Night"))  # written, not yet read
    bench.say(ALICE, ALICE, "/daily")
    assert bench.last(ALICE).text.startswith("The Daily has not begun yet.")
    svc.daily.set_status(draft, "approved")
    svc.switches.set("daily", False)
    bench.say(ALICE, ALICE, "/daily")
    assert bench.last(ALICE).text.startswith("The Daily has not begun yet.")
    assert svc.db.query("SELECT * FROM daily_days") == []  # and no day was spent on asking
    svc.switches.set("daily", True)
    bench.say(ALICE, ALICE, "/daily")
    assert "🗓 The Daily · The Lamp Road, chapter 1." in bench.scenes(ALICE)[-1].text


# -- one go each ---------------------------------------------------------------------------------


@pytest.mark.parametrize("rolls", [[2] * 100, [19] * 100, None])
def test_the_days_chapter_ends_inside_its_turns_whatever_the_dice(
    svc: Services, rolls: list[int] | None
) -> None:
    # A chapter is five turns, and its last decision is a scene of its own beyond them. On
    # dice that fail every roll its work is not done in five: its last moment is put to the
    # player, which is one turn more, and with the finale that makes seven.
    dice = FixedDice(rolls) if rolls else FixedDice(seed=11)
    bench = make_bench(svc, confirmed=[ALICE], plans=True, dice=dice)
    bench.tg.add_user(ALICE, "Alice")
    svc.switches.set("daily", True)
    approve(svc, "The First Night")
    play_today(bench, ALICE)
    ended = svc.events.recent("story.ended")[0]["props"]
    assert ended["form"] == "daily" and ended["ending"]
    assert turn_budget("daily") == 5 and ended["turns"] <= daily_turns(bench)
    if rolls and rolls[0] == 2:
        assert ended["turns"] == 7  # past its chapter by those two, and no further


def test_a_player_gets_one_go_at_the_days_chapter_and_then_sees_how_it_ended(bench: Bench) -> None:
    svc = bench.services
    approve(svc, "The First Night")
    play_today(bench, ALICE)
    state = bench.services.events.recent("story.ended")[0]["props"]
    assert state["form"] == "daily" and state["turns"] <= daily_turns(bench)  # about five minutes
    ending = bench.scenes(ALICE)[-1]
    labels = [b["text"] for b in ending.buttons()]
    assert "📖 Tell another story" in labels and not any("Continue" in text for text in labels)
    assert not any("again" in text for text in labels)  # the Daily is told once
    card = bench.last(ALICE)
    assert card.text.startswith(
        "🗓 The Daily · The Lamp Road, chapter 1.\nYou reached “The Light Returns”."
    )
    assert "You are among the first today." in card.text
    assert "Tomorrow's chapter opens at midnight UTC" in card.text
    (button,) = card.buttons()
    sent = parse_qs(urlparse(button["url"]).query)
    assert sent["url"] == ["https://t.me/paracosm_test_bot?start=daily"]
    assert sent["text"][0].startswith("I played today's chapter of The Lamp Road in Paracosm")
    # It is everyone's chapter: no stamp of its own, and no second card.
    assert svc.passport.stamps(pid(bench, ALICE)) == []
    assert not any(t.startswith("🎴") for t in bench.tg.texts(ALICE))
    # Asking again is not a second go.
    scenes = len(bench.scenes(ALICE))
    bench.say(ALICE, ALICE, "/daily")
    assert bench.last(ALICE).text.startswith("🗓 The Daily · The Lamp Road, chapter 1.\nYou reached")
    assert len(bench.scenes(ALICE)) == scenes


def test_a_chapter_left_half_way_is_brought_back_and_the_story_it_interrupted_is_kept(
    bench: Bench,
) -> None:
    approve(bench.services, "The First Night")
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    move(bench, ALICE)
    bench.say(ALICE, ALICE, "/daily")
    move(bench, ALICE)
    bench.say(ALICE, ALICE, "/daily")
    assert "Today's chapter, where you left it." in bench.scenes(ALICE)[-1].text
    assert bench.state(ALICE).turn == 1 and bench.state(ALICE).form == "daily"
    bench.say(ALICE, ALICE, "/saves")
    shelf = bench.last(ALICE).text
    assert "1. The First Night" in shelf and "2. The Drowned Light" in shelf


def test_a_friend_who_opens_the_link_begins_todays_chapter_after_one_tap(bench: Bench) -> None:
    approve(bench.services, "The First Night")
    bench.say(MAKER, MAKER, "/start daily")  # someone who has never played
    card = bench.last(MAKER)
    assert [b["text"] for b in card.buttons()] == ["▶️ Begin today's chapter (I am 18 or over)"]
    bench.tap(MAKER, MAKER, 0)
    assert "🗓 The Daily · The Lamp Road, chapter 1." in bench.scenes(MAKER)[-1].text
    assert bench.state(MAKER).form == "daily"


def test_the_daily_is_played_alone_and_waits_when_free_play_is_paused(bench: Bench) -> None:
    svc = bench.services
    approve(svc, "The First Night")
    bench.tg.add_group(GROUP, "The Table")
    bench.say(GROUP, ALICE, "/daily")
    assert bench.last(GROUP).text.startswith("Today's chapter is played in your own chat")
    svc.switches.set("free_play_paused", True)
    bench.say(ALICE, ALICE, "/daily")
    assert (
        bench.state_or_none(ALICE) is None
        and svc.daily.play(svc.daily.date(), pid(bench, ALICE)) is None
    )


# -- how everyone chose --------------------------------------------------------------------------


def test_with_enough_players_everyone_who_finishes_sees_how_the_day_went(bench: Bench) -> None:
    approve(bench.services, "The First Night")
    for user in (ALICE, BOB, CARA):
        play_today(bench, user)
    for user in (DAN, EVE):
        play_today(bench, user, mercy=True)
    card = tally(bench, EVE)
    assert "You reached “A Light and a Second Chance”." in card
    assert "How everyone's go ended, so far (5 players):" in card
    lines = card.splitlines()
    assert lines[lines.index("How everyone's go ended, so far (5 players):") + 1 :][:2] == [
        "  60% “The Light Returns”",
        "  40% “A Light and a Second Chance”",
    ]
    # Someone who finished earlier asks again and sees the day as it stands now.
    bench.say(ALICE, ALICE, "/daily")
    assert "60% “The Light Returns”" in bench.last(ALICE).text
    found = stats.gather(bench.services, 1, {DEMO_ID})
    assert found["stories"]["by_world"] == {"the daily": {"started": 5, "finished": 5}}


def test_what_most_players_did_is_where_tomorrows_chapter_opens(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    first, second = approve(svc, "The First Night", "The Second Night")
    play_today(bench, ALICE, mercy=True)
    play_today(bench, BOB, mercy=True)
    play_today(bench, CARA)
    day_one = svc.daily.date()
    clock.advance(DAY)
    bench.say(ALICE, ALICE, "/daily")
    opening = bench.scenes(ALICE)[-1].text
    assert "🗓 The Daily · The Lamp Road, chapter 2." in opening
    assert (
        "Yesterday most players reached “A Light and a Second Chance”. Today begins from there."
        in opening
    )
    assert bench.state(ALICE).title == "The Second Night"
    # The narrator is told too, in the story's own recap.
    assert bench.state(ALICE).recap.startswith("Before this chapter: A Light and a Second Chance.")
    closed = svc.db.query_one("SELECT * FROM daily_days WHERE day = ?", (day_one,))
    assert closed is not None and closed["canon"] == "mercy" and closed["daily_id"] == first
    assert svc.daily.entry_of(svc.daily.date()).id == second  # type: ignore[union-attr]
    # A line the maker wrote for that ending is used in place of the plain one.
    assert main_line(svc, second, "mercy", "Brine is back at his watch, and he owes you.")
    bench.say(BOB, BOB, "/daily")
    assert "chapter 2. Brine is back at his watch, and he owes you." in bench.scenes(BOB)[-1].text


def main_line(svc: Services, daily_id: int, ending: str, line: str) -> bool:
    return svc.daily.set_previously(daily_id, ending, line)


def test_a_tie_goes_to_the_ending_the_chapter_lists_first(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    approve(svc, "The First Night", "The Second Night")
    play_today(bench, ALICE)
    play_today(bench, BOB, mercy=True)
    day = svc.daily.date()
    assert [ending for ending, _ in svc.daily.tally(day)] == ["mercy", "saved"]
    clock.advance(DAY)
    svc.daily.today()
    closed = svc.db.query_one("SELECT canon FROM daily_days WHERE day = ?", (day,))
    assert closed is not None and closed["canon"] == "mercy"


def test_when_nothing_new_is_written_an_earlier_chapter_runs_again(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    first, second = approve(svc, "The First Night", "The Second Night")
    seen = []
    for _ in range(5):
        today = svc.daily.today()
        assert today is not None
        seen.append((today.entry.id, today.rerun))
        clock.advance(DAY)
    assert seen == [(first, False), (second, False), (first, True), (second, True), (first, True)]
    # A rerun is a new day: everyone has a go again.
    play_today(bench, ALICE)
    clock.advance(2 * DAY)
    play_today(bench, ALICE)
    assert (
        len(svc.db.query("SELECT * FROM daily_plays WHERE player_id = ?", (pid(bench, ALICE),)))
        == 2
    )
    # A chapter the maker takes back is not run again.
    svc.daily.set_status(first, "retired")
    clock.advance(DAY)
    for _ in range(3):
        today = svc.daily.today()
        assert today is not None and today.entry.id == second
        clock.advance(DAY)


def test_a_chapter_does_not_run_before_the_one_it_follows(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    first = svc.daily.add(SERIAL, *chapter("The First Night"))  # still a draft
    second = svc.daily.add(SERIAL, *chapter("The Second Night"))
    svc.daily.set_status(second, "approved")
    assert svc.daily.today() is None
    svc.daily.set_status(first, "approved")
    today = svc.daily.today()
    assert today is not None and today.entry.id == first


def test_a_chapter_retired_before_it_ran_gives_its_place_to_the_next_one_written(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    one, two, three = approve(svc, "The First Night", "The Second Night", "The Third Night")
    svc.daily.set_status(two, "retired")
    assert svc.daily.next_place(SERIAL) == 2
    again = svc.daily.add(SERIAL, *chapter("The Second Night Again"), premise="the  road floods")
    rewritten = svc.daily.get(again)
    assert rewritten is not None and again == two  # the same place, and the same number
    assert (rewritten.chapter, rewritten.status) == (2, "draft")
    assert rewritten.world.title == "The Second Night Again"
    assert rewritten.premise == "the road floods"
    assert svc.daily.next_place(SERIAL) == 4
    # The third night waits for the second to be read and approved, as it did before.
    today = svc.daily.today()
    assert today is not None and today.entry.id == one
    clock.advance(DAY)
    today = svc.daily.today()
    assert today is not None and (today.entry.id, today.rerun) == (one, True)
    svc.daily.set_status(two, "approved")
    clock.advance(DAY)
    today = svc.daily.today()
    assert today is not None and (today.entry.id, today.rerun) == (two, False)
    clock.advance(DAY)
    today = svc.daily.today()
    assert today is not None and (today.entry.id, today.rerun) == (three, False)
    assert today.before is not None and today.before.id == two


def test_a_chapter_retired_for_good_does_not_hold_up_the_ones_after_it(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    one, two, three = approve(svc, "The First Night", "The Second Night", "The Third Night")
    today = svc.daily.today()
    assert today is not None and today.entry.id == one
    svc.daily.set_status(two, "retired")
    clock.advance(DAY)
    today = svc.daily.today()
    assert today is not None and (today.entry.id, today.rerun) == (three, False)
    assert today.before is not None and today.before.id == one  # it follows the first night
    # A chapter that has run keeps its place when it is retired: what happened, happened.
    svc.daily.set_status(one, "retired")
    fourth = svc.daily.add(SERIAL, *chapter("The Fourth Night"))
    made = svc.daily.get(fourth)
    assert made is not None and made.chapter == 2  # only the one that never ran is replaced
    assert svc.daily.get(one) is not None and svc.daily.get(one).status == "retired"  # type: ignore[union-attr]


def test_deleting_an_account_takes_its_goes_and_leaves_what_happened(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    approve(svc, "The First Night", "The Second Night")
    play_today(bench, ALICE, mercy=True)
    day = svc.daily.date()
    old = pid(bench, ALICE)
    clock.advance(DAY)
    svc.daily.today()  # the day is written down
    bench.say(ALICE, ALICE, "/deletemydata")
    bench.tap(ALICE, ALICE, 0)
    bench.run_jobs()
    assert svc.db.query("SELECT * FROM daily_plays WHERE player_id = ?", (old,)) == []
    closed = svc.db.query_one("SELECT canon FROM daily_days WHERE day = ?", (day,))
    assert closed is not None and closed["canon"] == "mercy"


# -- writing a chapter ---------------------------------------------------------------------------


def test_the_maker_drafts_reads_and_approves_a_chapter_from_the_command_line(
    svc: Services, capsys: pytest.CaptureFixture[str]
) -> None:
    base = [
        "--config",
        str(svc.config.home.parent / "paracosm.toml"),
        "--home",
        str(svc.config.home),
    ]
    assert main([*base, "daily"]) == 0
    assert "The Daily is off" in capsys.readouterr().out
    words = ["a", "lamplighter", "finds", "every", "lamp", "on", "the", "road", "already", "lit"]
    assert main([*base, "daily", "draft", "--serial", SERIAL, "--fake-llm", *words]) == 0
    shown = capsys.readouterr().out
    assert f"#1  {SERIAL}, chapter 1  [draft]" in shown and "It opens:" in shown
    assert "It can end (players are never shown this before they finish):" in shown
    assert "paracosm daily approve 1" in shown
    entry = svc.daily.get(1)
    assert entry is not None and dailytool.check(entry.spine) == ""
    assert svc.daily.today() is None  # a draft is not played
    assert main([*base, "daily", "approve", "1"]) == 0
    assert "[approved]" in capsys.readouterr().out
    assert main([*base, "daily", "on"]) == 0
    assert "the Daily is on (1 approved chapters)" in capsys.readouterr().out
    # The next chapter keeps the same hero.
    assert main([*base, "daily", "draft", "--serial", SERIAL, "--fake-llm", "the", "road", "floods",
                 "and", "the", "lamps", "go", "out", "one", "by", "one"]) == 0  # fmt: skip
    capsys.readouterr()
    again = svc.daily.get(2)
    assert again is not None and again.chapter == 2
    assert again.world.cast[0].name == entry.world.cast[0].name
    assert (
        main([*base, "daily", "line", "2", entry.spine.endings[0].id, "The", "lamps", "held."]) == 0
    )
    assert "the next chapter opens: The lamps held." in capsys.readouterr().out
    assert main([*base, "daily", "retire", "2"]) == 0 and "[retired]" in capsys.readouterr().out
    assert main([*base, "daily", "show", "9"]) == 1


def test_a_premise_that_crosses_a_line_or_leans_on_a_property_is_not_drafted(
    bench: Bench,
) -> None:
    svc = bench.services
    svc.blocklist.add("Moonbase Zebra")
    with pytest.raises(dailytool.DraftRefused, match="not be used here"):
        dailytool.draft(bench.engine, SERIAL, "a night on Moonbase Zebra with the crew")
    plan = demo_spine()
    assert dailytool.check(plan) == "a daily is one chapter, and this plan has 3"
    plan.chapters, plan.endings = plan.chapters[:1], plan.endings[:1]
    assert dailytool.check(plan).startswith("a daily needs at least two endings")
    assert svc.daily.entries() == []


def test_a_week_is_written_from_a_file_of_premises_and_carries_on_where_it_stopped(
    svc: Services, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = [
        "--config",
        str(svc.config.home.parent / "paracosm.toml"),
        "--home",
        str(svc.config.home),
    ]
    file = tmp_path / "week.toml"
    file.write_text(
        'serial = "The Far Bank"\npremises = [\n'
        '  "A ferry keeper carries a child with a lantern across a river in a rising wind.",\n'
        '  "Tonight the passenger is a mapmaker who asks to be left in mid-river.",\n'
        '  "A night on Moonbase Zebra with the crew.",\n'
        '  "Tonight two passengers arrive at once and the ferry carries only one.",\n]\n'
    )
    svc.blocklist.add("Moonbase Zebra")  # the third premise is one the game will not write
    assert main([*base, "daily", "week", "--file", str(file), "--fake-llm"]) == 1
    captured = capsys.readouterr()
    assert "Writing The Far Bank: 4 chapters" in captured.out
    assert "#1  The Far Bank, chapter 1  [draft]" in captured.out
    assert "#2  The Far Bank, chapter 2  [draft]" in captured.out
    assert "Stopped at the next chapter" in captured.err and "not be used here" in captured.err
    one, two = svc.daily.get(1), svc.daily.get(2)
    assert one is not None and two is not None and svc.daily.get(3) is None
    assert two.world.cast[0].name == one.world.cast[0].name  # the same hero, night after night
    assert svc.daily.today() is None  # nothing is played until it is approved

    # The premise is changed, and the same command carries on: nothing is written twice.
    file.write_text(file.read_text().replace(
        "A night on Moonbase Zebra with the crew.",
        "Tonight a man boards with a sealed crate, and something inside it knocks.",
    ))  # fmt: skip
    assert main([*base, "daily", "week", "--file", str(file), "--fake-llm"]) == 0
    out = capsys.readouterr().out
    assert "chapter 3  [draft]" in out and "chapter 4  [draft]" in out
    assert "chapter 1  [draft]" not in out
    assert "paracosm daily approve <number>" in out
    assert [e.chapter for e in svc.daily.entries()] == [1, 2, 3, 4]
    assert main([*base, "daily", "week", "--file", str(file), "--fake-llm"]) == 0
    assert "already has every chapter of this week" in capsys.readouterr().out
    assert main([*base, "daily", "week", "--file", str(tmp_path / "missing.toml")]) == 2

    # A chapter the maker did not like is retired, and the same command writes it afresh
    # from its premise, in its own place.
    assert main([*base, "daily", "retire", "2"]) == 0
    capsys.readouterr()
    assert main([*base, "daily", "week", "--file", str(file), "--fake-llm"]) == 0
    out = capsys.readouterr().out
    assert "#2  The Far Bank, chapter 2  [draft]" in out and "chapter 3  [draft]" not in out
    assert "Written from: Tonight the passenger is a mapmaker" in out
    assert [(e.id, e.chapter, e.status) for e in svc.daily.entries()] == [
        (1, 1, "draft"), (2, 2, "draft"), (3, 3, "draft"), (4, 4, "draft"),
    ]  # fmt: skip

    # A second week of the same serial follows the first.
    more = tmp_path / "week-two.toml"
    more.write_text(
        'serial = "The Far Bank"\npremises = [\n'
        '  "Tonight the ferry bell rings from the far bank, where nobody has ever stood.",\n]\n'
    )
    assert main([*base, "daily", "week", "--file", str(more), "--fake-llm"]) == 0
    assert "#5  The Far Bank, chapter 5  [draft]" in capsys.readouterr().out


def test_the_names_a_plan_uses_are_found_and_a_chapters_title_is_its_own() -> None:
    truth = (
        "The grey passenger, Hollis Reck, is a broker for the mill owners. In the crate is a "
        "river warden of the old folk named Sorrel. Reck means to sell her. The sound is the "
        "Sunken Bell; Pell Darrow's boat follows. Darrow was keeper here before Bram."
    )
    found = dailytool.names_in(truth, frozenset({"bram", "ashdown"}))
    # A family name alone adds nothing beside the whole name, and the hero is left out.
    assert found == ["Hollis Reck", "Sorrel", "Sunken Bell", "Pell Darrow"]
    assert dailytool.names_in("Nothing here is named. It is only a river.") == []
    assert dailytool.own_title("The Far Bank: The Singing Ice", "The Far Bank") == "The Singing Ice"
    assert dailytool.own_title("the far bank \u2014 what knocks", "The Far Bank") == "What knocks"
    assert dailytool.own_title("The Far Bank", "The Far Bank") == "The Far Bank"
    assert dailytool.own_title("The Farthest Bank", "The Far Bank") == "The Farthest Bank"


def test_the_next_chapters_writer_is_told_what_the_earlier_ones_settled(bench: Bench) -> None:
    svc = bench.services
    first = dailytool.draft(bench.engine, "The Far Bank", "A ferry keeper carries a child.")
    hero = first.world.cast[0]
    # What the first night's plan really said is the maker's own, and it is kept.
    first.spine.truth = "The child, Linnet Moss, drowned here a year ago. Tam Orrin kept the ferry."
    with svc.db.tx() as conn:
        conn.execute(
            "UPDATE dailies SET spine = ? WHERE id = ?",
            (json.dumps(first.spine.to_json()), first.id),
        )
    fake = bench.engine.models.models["fake"]
    before = len(fake.calls)  # type: ignore[attr-defined]
    second = dailytool.draft(bench.engine, "The Far Bank", "Tonight the river is frozen.")
    opening, plan = fake.calls[before:]  # type: ignore[attr-defined]
    for sent in (opening.user, plan.user):
        assert f"Chapter 1, {first.world.title}." in sent
        assert "What was true: The child, Linnet Moss, drowned here a year ago." in sent
        assert "Names the earlier chapters used: Linnet Moss, Tam Orrin." in sent
        assert "Anyone new has a name of their own" in sent
    # The premise stays a description; the serial is the game's own word, kept apart from it.
    described = opening.user.split("THE PLAYER'S DESCRIPTION")[1]
    assert "Tonight the river is frozen." in described and "serial" not in described
    assert "This is chapter 2 of a serial called The Far Bank" in opening.user
    assert f"The hero is the same person as before: {hero.name}, {hero.concept}." in opening.user
    assert second.chapter == 2 and second.world.cast[0].name == hero.name
    assert not second.world.title.startswith("The Far Bank:")
    # The first chapter of a serial is told nothing: there is nothing before it.
    assert "WHERE THIS STORY SITS" not in fake.calls[before - 2].user  # type: ignore[attr-defined]


def test_the_first_week_that_ships_is_seven_premises_of_one_serial() -> None:
    serial, premises = dailytool.read_week()
    assert serial == "The Far Bank" and len(premises) == 7
    assert all(40 < len(p) < 400 for p in premises)
    assert len(set(premises)) == 7
