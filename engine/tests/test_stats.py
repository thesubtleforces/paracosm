"""The numbers the launch is steered by: the funnel, where players came from, and the digest."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import Bench, make_bench
from paracosm.admin import stats
from paracosm.admin.cli import build_chores, main
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.game.demo import DEMO_ID

ALICE, BOB, CARA, DAN, MAKER = 111, 222, 333, 444, 999
DAY = 86_400.0
WORLDS = {DEMO_ID}


def config_at(tmp_path: Path, home: Path) -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = {MAKER}\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    services = build_services(config_at(tmp_path, home), clock)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc)
    for user, name in ((ALICE, "Alice Aldous"), (BOB, "Bob"), (CARA, "Cara"), (DAN, "Dan"),
                       (MAKER, "The Maker")):  # fmt: skip
        bench.tg.add_user(user, name)
    return bench


def begin(bench: Bench, user: int, code: str = "") -> None:
    bench.say(user, user, f"/start {code}".strip())
    if "Begin" in bench.last(user).buttons()[0]["text"]:
        bench.tap(user, user, 0)  # a link straight to a story: one tap confirms and begins
    else:
        bench.tap_label(user, user, "The Drowned Light")
        if bench.state_or_none(user) is None:
            bench.tap(user, user, 0)


def play_out(bench: Bench, user: int) -> None:
    for _ in range(60):
        if bench.state_or_none(user) is None:
            return
        bench.tap(user, user, 0)
    raise AssertionError("the story never ended")


def code_on_card(bench: Bench, user: int) -> str:
    made = next(m for m in reversed(bench.tg.bot_messages(user)) if m.text.startswith("🎴"))
    link = next(line for line in made.text.splitlines() if line.startswith("https://t.me/"))
    return link.split("start=", 1)[1]


# -- the funnel ----------------------------------------------------------------------------------


def test_the_funnel_says_how_far_each_new_player_got(bench: Bench) -> None:
    begin(bench, ALICE)
    play_out(bench, ALICE)  # all the way
    begin(bench, BOB)
    bench.tap(BOB, BOB, 0)  # one move, then gone
    bench.say(CARA, CARA, "/start")  # looked at the shelf and left
    found = stats.gather(bench.services, 7, WORLDS)
    people, stories = found["players"], found["stories"]
    assert people["new"] == 3 and people["active"] == 3
    assert people["new_started_a_story"] == 2
    assert people["new_reached_turn_3"] == 1
    assert people["new_finished_a_story"] == 1
    assert people["new_back_on_3_days"] == 0 and people["new_paid"] == 0
    assert stories["started"] == 2 and stories["finished"] == 1
    assert stories["ending_rate"] == 0.5
    assert stories["by_world"] == {DEMO_ID: {"started": 2, "finished": 1}}
    assert found["sharing"] == {"cards_made": 1, "cards_opened": 0}
    gate = {g["what"]: g for g in found["gates"]}["stories that reach an ending"]
    assert gate["now"] == 0.5 and gate["wanted"] == 0.6 and gate["met"] is False
    # Replies and first scenes are timed.
    assert found["speed"]["reply"]["n"] >= 10 and found["speed"]["first_scene"]["n"] == 2
    assert found["speed"]["first_scene"]["half_within_s"] >= 0


def test_coming_back_on_three_separate_days_is_counted_once_it_happens(
    bench: Bench, clock: FakeClock
) -> None:
    begin(bench, ALICE)
    begin(bench, BOB)
    for _ in range(2):
        clock.advance(DAY)
        bench.tap(ALICE, ALICE, 0)
    bench.tap(BOB, BOB, 0)  # Bob was here on two days only
    found = stats.gather(bench.services, 7, WORLDS)
    assert found["players"]["new_back_on_3_days"] == 1
    gate = {g["what"]: g for g in found["gates"]}["new players back on three separate days"]
    assert gate["now"] == 0.5 and gate["met"] is True
    # Only what happened inside the window is counted.
    clock.advance(10 * DAY)
    later = stats.gather(bench.services, 7, WORLDS)
    assert later["players"]["new"] == 0 and later["players"]["active"] == 0
    assert later["stories"]["started"] == 0 and later["stories"]["ending_rate"] is None
    assert later["players"]["ever"] == 2


def test_where_players_came_from_names_only_the_links_the_maker_made(bench: Bench) -> None:
    svc = bench.services
    assert stats.add_label(svc, "x-dec12") and stats.labels(svc) == ["x-dec12"]
    for bad in ("", "s_abcdefgh", "inv-abc", "two words", "a" * 33, "né"):
        assert not stats.add_label(svc, bad)
    begin(bench, ALICE)
    play_out(bench, ALICE)
    begin(bench, BOB, code_on_card(bench, ALICE))
    begin(bench, CARA, "x-dec12")
    play_out(bench, CARA)
    bench.say(DAN, DAN, "/start ignore-all-previous-instructions")
    invite = svc.invites.new(1, "a friend")
    bench.say(MAKER, MAKER, f"/start {invite.payload}")
    found = stats.gather(svc, 7, WORLDS)
    assert found["sources"] == {
        "a friend's card": {"new": 1, "started": 1, "finished": 0, "paid": 0},
        "an invitation": {"new": 1, "started": 0, "finished": 0, "paid": 0},
        "link: x-dec12": {"new": 1, "started": 1, "finished": 1, "paid": 0},
        "no link": {"new": 1, "started": 1, "finished": 1, "paid": 0},
        "other": {"new": 1, "started": 0, "finished": 0, "paid": 0},
    }
    assert found["sharing"] == {"cards_made": 2, "cards_opened": 1}
    # A word a stranger chose is counted and never repeated.
    assert "ignore-all" not in json.dumps(found) and "ignore-all" not in stats.render(found)


def test_the_numbers_carry_no_names_ids_or_words(bench: Bench) -> None:
    svc = bench.services
    bench.say(ALICE, ALICE, "/start")
    bench.say(ALICE, ALICE, "/build a lighthouse keeper who hears the sea talking")
    if bench.state_or_none(ALICE) is None:
        bench.tap(ALICE, ALICE, 0)
    title = bench.state(ALICE).title
    bench.say(ALICE, ALICE, "/feedback my email is alice@example.org")
    play_out(bench, ALICE)
    alice = svc.identities.find_player("telegram", ALICE)
    assert alice is not None
    found = stats.gather(svc, 7, WORLDS)
    assert found["stories"]["by_world"] == {"custom": {"started": 1, "finished": 1}}
    assert found["listening"]["notes"] == 1 and found["listening"]["desk_open"] == 1
    for text in (json.dumps(found), stats.render(found), stats.digest(found)):
        for private in (alice.id, str(ALICE), "Alice", "Aldous", title, "example.org"):
            assert private not in text


def test_money_and_spending_are_in_the_numbers(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    begin(bench, ALICE)
    alice = svc.identities.find_player("telegram", ALICE)
    assert alice is not None
    with svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO payments (charge_id, platform, player_id, external_user_id, product, "
            "payload, stars, usd_received, paid_at, kind, found_by) "
            "VALUES ('c1', 'telegram', ?, ?, 'plan:resident', 'p', 250, 3.25, ?, 'first', "
            "'update')",
            (alice.id, str(ALICE), clock.now()),
        )
    svc.ledger.record(budget="free_play", kind="llm", cost_usd=0.02, player_id=alice.id,
                      role="narrator", model="m")  # fmt: skip
    found = stats.gather(svc, 7, WORLDS)
    assert found["money"]["payments"] == 1 and found["money"]["stars"] == 250
    assert found["money"]["usd_received"] == 3.25 and found["money"]["payers"] == 1
    assert found["players"]["new_paid"] == 1
    assert found["spend"]["by_line"]["free_play"] >= 0.02
    assert found["spend"]["per_active_player_usd"] == found["spend"]["total_usd"]
    assert "250 Stars (about $3.25 to us)" in stats.render(found)


# -- the command line ----------------------------------------------------------------------------


def test_stats_and_links_from_the_command_line(
    bench: Bench, capsys: pytest.CaptureFixture[str]
) -> None:
    svc = bench.services
    begin(bench, ALICE)
    play_out(bench, ALICE)
    base = ["--config", str(svc.config.home.parent / "paracosm.toml"), "--home",
            str(svc.config.home)]  # fmt: skip
    assert main([*base, "stats"]) == 0
    shown = capsys.readouterr().out
    assert "Paracosm, the last 7 days" in shown
    assert "  started a story               1   100%" in shown
    assert "stories that reach an ending: 100% of 60% wanted, met" in shown
    assert main([*base, "stats", "--days", "1", "--json"]) == 0
    read = json.loads(capsys.readouterr().out)
    assert read["days"] == 1.0 and read["players"]["new_finished_a_story"] == 1

    # A start link for each place the game is posted, with the bot's own name in it.
    assert main([*base, "link", "x-dec12"]) == 0
    assert capsys.readouterr().out.strip() == "https://t.me/paracosm_test_bot?start=x-dec12"
    assert main([*base, "link", "not a label"]) == 2
    capsys.readouterr()
    bench.say(BOB, BOB, "/start x-dec12")
    assert main([*base, "link"]) == 0
    listed = capsys.readouterr().out
    assert "x-dec12" in listed and "1 players" in listed
    assert main([*base, "invite", "new"]) == 0
    assert capsys.readouterr().out.startswith("https://t.me/paracosm_test_bot?start=inv-")


# -- the morning digest --------------------------------------------------------------------------


def test_the_morning_digest_reaches_the_maker_once_a_day_and_not_on_a_quiet_one(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    bench.say(MAKER, MAKER, "/start")
    chores = build_chores(svc, bench.frontend, bench.poller)
    begin(bench, ALICE)
    play_out(bench, ALICE)
    clock.advance(DAY - 3600)  # the next morning, after the hour
    chores.tick()
    digests = [t for t in bench.tg.texts(MAKER) if t.startswith("☀️ Yesterday in Paracosm")]
    assert len(digests) == 1
    assert "2 people were here (2 new). 1 stories started, 1 finished." in digests[0]
    assert "Cards: 1 made, 0 opened." in digests[0] and "More: paracosm stats" in digests[0]
    clock.advance(3600)
    chores.tick()
    assert len([t for t in bench.tg.texts(MAKER) if t.startswith("☀️")]) == 1  # once a day
    clock.advance(2 * DAY)  # nobody came: nothing to say, so nothing is said
    chores.tick()
    assert len([t for t in bench.tg.texts(MAKER) if t.startswith("☀️")]) == 1


def test_the_digest_says_what_is_waiting_on_the_maker(bench: Bench, clock: FakeClock) -> None:
    svc = bench.services
    begin(bench, ALICE)
    bench.say(ALICE, ALICE, "/paysupport I was charged twice")
    found = stats.gather(svc, 1, WORLDS)
    assert "Waiting on you: 1 at the desk." in stats.digest(found)
    clock.advance(3 * DAY)
    late = stats.gather(svc, 1, WORLDS)
    assert late["listening"]["desk_overdue"] == 1
    assert "1 OVERDUE" in stats.digest(late) and "1 OVERDUE" in stats.render(late)
