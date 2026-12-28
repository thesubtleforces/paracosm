"""The price list in charge: what a Visitor gets, what a plan gives, what is counted, and
which budget pays."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from helpers import Bench, as_read, make_bench, make_router
from paracosm.admin.cli import main
from paracosm.admin.econ import cost_of_use, full_use, load_assumptions
from paracosm.app import OPENED_KEY, Services, build_services
from paracosm.billing.entitlements import (
    COMP_LINE,
    PAID_LINE,
    PLAY_AS_DAYS,
    UNCOUNTED,
    day_of,
    in_words,
)
from paracosm.billing.plans import CatalogueError, load_catalogue
from paracosm.clock import FakeClock
from paracosm.config import Config, load_config
from paracosm.core.engine import Engine
from paracosm.game.demo import DEMO_ID, demo_library
from paracosm.game.models import Character
from paracosm.game.worlds import WorldLibrary
from paracosm.llm.fakes import scripted_models
from paracosm.llm.roles import ModelRouter
from paracosm.store.identities import Player
from test_party import GROUP, press, seat_users, table_library

ALICE, BOB, CARA, DAN = 111, 222, 333, 444
MAKER = 999
DAY = 86_400.0
IDEA = "A lighthouse at the edge of a desert of glass, where travellers trade memories for water"


@pytest.fixture
def open_config(tmp_path: Path, home: Path) -> Config:
    """The doors open to everyone: nobody plays on the pilot's plan."""
    path = tmp_path / "paracosm.toml"
    path.write_text('[access]\nmode = "open"\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(open_config: Config, clock: FakeClock) -> Iterator[Services]:
    services = build_services(open_config, clock)
    yield services
    services.close()


@pytest.fixture
def bench(svc: Services) -> Bench:
    bench = make_bench(svc, confirmed=[ALICE, BOB], plans=True)
    bench.tg.add_user(ALICE, "Alice")
    bench.tg.add_user(BOB, "Bob")
    return bench


def player(bench: Bench, user: int = ALICE) -> Player:
    found = bench.services.identities.player_for("telegram", user)
    return found


def give(bench: Bench, user: int, plan: str, source: str = "comp", days: float = 30) -> None:
    svc = bench.services
    svc.grants.give(
        player(bench, user).id, f"plan:{plan}", source, expires_at=svc.clock.now() + days * DAY
    )


def start_story(bench: Bench, user: int = ALICE) -> None:
    bench.say(user, user, "/start")
    bench.tap_label(user, user, "The Drowned Light")
    bench.answer_who(user, user)  # asked, from a second story on


def play_out(bench: Bench, user: int = ALICE, limit: int = 60) -> int:
    """Tap the first choice until the story ends. Returns how many scenes that took."""
    scenes = 0
    for _ in range(limit):
        if bench.state_or_none(user) is None:
            break
        bench.tg.tap_button(user, user, 0)
        bench.pump()
        scenes += 1
    return scenes


def shrink(bench: Bench, plan: str, **allowances: int) -> None:
    """Make a plan's allowances small enough to reach in a test."""
    catalogue = bench.services.catalogue
    old = catalogue.plans[plan]
    catalogue.plans[plan] = replace(old, allowances={**old.allowances, **allowances})


# -- the price list ----------------------------------------------------------------------------


def test_the_price_list_is_read_from_one_file() -> None:
    catalogue = load_catalogue()
    assert [(p.name, p.stars) for p in catalogue.on_sale()] == [
        ("Resident", 250), ("Worldbuilder", 750),
    ]  # fmt: skip
    assert catalogue.price("plan:architect") == 1500 and not catalogue.on_sale_now("plan:architect")
    assert catalogue.price("chronicle") == 100 and catalogue.price("nothing") is None
    resident = catalogue.plan("plan:resident")
    assert resident is not None and resident.allowance("turns") == 800 and resident.form == "full"
    assert catalogue.free.new_stories_per_week == 2 and catalogue.grace_days == 2


def test_a_price_list_that_makes_no_sense_is_refused(tmp_path: Path) -> None:
    good = Path(load_catalogue.__globals__["TIERS_PATH"]).read_text()
    for find, bad in (
        ("stars = 250", "stars = 0"),
        ("stars = 750", "stars = 20000"),
        ("rank = 2", "rank = 1"),
        ("turns = 800", "turns = -5"),
    ):
        path = tmp_path / "tiers.toml"
        path.write_text(good.replace(find, bad, 1))
        with pytest.raises(CatalogueError):
            load_catalogue(path)


# -- a Visitor ---------------------------------------------------------------------------------


def test_a_visitor_plays_short_stories_and_so_many_new_ones_a_week(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    for _ in range(2):
        start_story(bench)
        assert bench.state(ALICE).form == "short"
        play_out(bench)
    assert svc.allowances.used(player(bench).id, "stories") == 2
    start_story(bench)  # a third, the same week
    said = bench.last(ALICE).text
    assert "Visitors begin 2 a week" in said and "The next one opens in about 7 days" in said
    assert bench.state_or_none(ALICE) is None
    assert svc.events.count("allowance.reached") == 1
    clock.advance(7 * DAY + 60)
    start_story(bench)
    assert bench.state(ALICE).turn == 0  # the week has turned


def test_someone_who_may_not_begin_another_story_is_told_so_and_never_asked_who_to_play(
    bench: Bench,
) -> None:
    """The question of who to play comes after everything that could say no: nobody
    chooses a hero for a story that then does not begin."""
    for _ in range(2):  # a Visitor begins two a week, and the second of them asked who
        start_story(bench)
        play_out(bench)
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    said = bench.last(ALICE)
    assert "Visitors begin 2 a week" in said.text and "Who will you be?" not in said.text
    assert not [b for b in said.buttons() if b["text"].startswith("🎭")]
    assert bench.state_or_none(ALICE) is None


def test_a_story_already_begun_is_never_stopped_by_the_weekly_limit(bench: Bench) -> None:
    start_story(bench)
    play_out(bench)
    start_story(bench)  # the second of the week
    for _ in range(3):
        bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 3  # it carries on although no new one could begin
    assert play_out(bench) > 0 and bench.state_or_none(ALICE) is None


def test_a_visitor_builds_one_world_a_week(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/build " + IDEA)
    assert bench.state(ALICE).form == "short"
    pid = player(bench).id
    assert bench.services.allowances.used(pid, "builds") == 1
    assert bench.services.allowances.used(pid, "stories") == 1  # a build is a new story too
    play_out(bench)
    bench.say(ALICE, ALICE, "/build " + IDEA)
    assert "Visitors build 1 a week" in bench.last(ALICE).text
    assert bench.state_or_none(ALICE) is None
    start_story(bench)  # a story off the shelf is still theirs to begin
    assert bench.state(ALICE).turn == 0


def test_a_visitor_hosts_one_table_a_week(svc: Services) -> None:
    bench = make_bench(svc, worlds=table_library(), plans=True)
    seat_users(bench)
    bench.say(GROUP, ALICE, "/start")
    press(bench, ALICE, "The Drowned Light")
    assert bench.state(GROUP).form == "table"
    assert svc.allowances.used(player(bench).id, "tables") == 1
    bench.say(GROUP, ALICE, "/new")
    press(bench, ALICE, "The Drowned Light")
    assert "Visitors host 1 a week" in bench.last(GROUP).text
    press(bench, BOB, "The Drowned Light")  # anyone else can host instead
    assert bench.state(GROUP).turn == 0


def test_limits_say_when_in_words_with_no_clock_to_get_wrong() -> None:
    assert in_words(1800) == "within the hour"
    assert in_words(5 * 3600) == "in about 5 hours"
    assert in_words(2.2 * DAY) == "in about 3 days"


# -- a plan ------------------------------------------------------------------------------------


def test_a_plan_gives_full_length_stories_and_no_weekly_limit(bench: Bench) -> None:
    give(bench, ALICE, "resident")
    for _ in range(3):
        start_story(bench)
        assert bench.state(ALICE).form == "full"
        bench.say(ALICE, ALICE, "/new")
    standing = bench.services.entitlements.standing(player(bench))
    assert standing.plan is not None and standing.plan.name == "Resident"
    assert standing.left("turns") == 800 and standing.left("builds") == 6


def test_every_scene_is_one_turn_counted_once(bench: Bench) -> None:
    give(bench, ALICE, "resident")
    start_story(bench)
    scenes = play_out(bench)
    pid = player(bench).id
    assert scenes >= 5
    assert bench.services.allowances.used(pid, "turns") == scenes
    assert bench.services.entitlements.standing(player(bench)).left("turns") == 800 - scenes


def test_when_a_plans_turns_are_used_the_player_is_a_visitor_until_it_renews(
    bench: Bench, clock: FakeClock
) -> None:
    shrink(bench, "resident", turns=3)
    give(bench, ALICE, "resident", days=90)
    start_story(bench)
    bench.tap(ALICE, ALICE, 0)
    bench.tap(ALICE, ALICE, 0)
    assert "last of your plan" not in bench.last(ALICE).text
    bench.tap(ALICE, ALICE, 0)  # the third and last turn of the period
    said = bench.last(ALICE).text
    assert "That was the last of your plan's 3 turns" in said and "play as a Visitor" in said
    svc = bench.services
    standing = svc.entitlements.standing(player(bench))
    assert standing.held is not None and standing.plan is None
    assert not svc.entitlements.is_paying(player(bench))
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 4  # the story in hand carries on all the same
    bench.say(ALICE, ALICE, "/new")
    start_story(bench)
    assert bench.state(ALICE).form == "short"  # and a new one is a Visitor's
    assert svc.events.count("allowance.reached") == 1
    clock.advance(30 * DAY + 60)  # the next 30 days of the same plan
    assert svc.entitlements.standing(player(bench)).left("turns") == 3
    bench.say(ALICE, ALICE, "/new")
    start_story(bench)
    assert bench.state(ALICE).form == "full"


def test_a_plan_allows_so_many_worlds_a_period(bench: Bench) -> None:
    shrink(bench, "resident", builds=1)
    give(bench, ALICE, "resident")
    bench.say(ALICE, ALICE, "/build " + IDEA)
    # A plan has more than one length of story, so it asks which. Asking uses nothing up.
    card = bench.last(ALICE)
    assert card.text.startswith("How long a story?")
    assert [b["text"] for b in card.buttons()] == ["🕯 Short", "📖 Full", "🎬 Feature"]
    bench.tap_label(ALICE, ALICE, "Full")
    assert bench.state(ALICE).form == "full"
    bench.say(ALICE, ALICE, "/new")
    bench.say(ALICE, ALICE, "/build " + IDEA)
    assert "all 1 worlds your plan allows" in bench.last(ALICE).text


def tiered_engine(svc: Services) -> Engine:
    """An engine whose three narrators are three different models, to see who wrote what."""
    models = {name: scripted_models(name) for name in ("everyday", "premium", "top")}
    routes = {
        "referee": {"default": ["everyday"]},
        "narrator": {"default": ["everyday"], "premium": ["premium"], "top": ["top"]},
        "planner": {"default": ["everyday"], "premium": ["premium"], "top": ["top"]},
    }
    router = ModelRouter(models, routes, svc.ledger, svc.events)
    return Engine(svc, router, demo_library())


def narrators(svc: Services) -> list[str]:
    rows = svc.db.query("SELECT model FROM usage_ledger WHERE role = 'narrator' ORDER BY id")
    return [str(r["model"]) for r in rows]


def test_the_premium_game_master_writes_while_its_turns_last(svc: Services) -> None:
    bench = make_bench(svc, confirmed=[ALICE], plans=True)
    bench.tg.add_user(ALICE, "Alice")
    engine = tiered_engine(svc)
    bench.frontend.engine = engine
    svc.entitlements.install(engine)
    engine.register("telegram", bench.frontend.deliverer)
    shrink(bench, "worldbuilder", premium_turns=2, top_beats=1)
    give(bench, ALICE, "worldbuilder")
    start_story(bench)
    for _ in range(3):
        bench.tap(ALICE, ALICE, 0)
    assert narrators(svc) == ["premium", "premium", "everyday"]
    assert "last of this period's 2 turns with the premium Game Master" in "\n".join(
        bench.tg.texts(ALICE)
    )
    play_out(bench)
    assert narrators(svc)[-1] == "top"  # the ending is the top writer's
    pid = player(bench).id
    assert svc.allowances.used(pid, "premium_turns") == 2
    assert svc.allowances.used(pid, "top_beats") == 1
    assert svc.entitlements.tier_for(player(bench), "planner", "plan") == "premium"


def test_a_table_seats_as_many_as_its_hosts_plan_allows(bench: Bench) -> None:
    ent = bench.services.entitlements
    assert ent.table_size(player(bench)) == 4
    give(bench, ALICE, "worldbuilder")
    assert ent.table_size(player(bench)) == 6
    assert ent.table_size(None) == 4


def six_hero_library() -> WorldLibrary:
    """The table's story with six heroes, as the starter worlds have."""
    library = table_library()
    world = library.get(DEMO_ID)
    assert world is not None
    for name, concept in (("Odo Marsh", "a salt merchant"), ("Senna Vale", "a pilot's widow")):
        world.cast.append(
            Character(
                seat="a",
                name=name,
                concept=concept,
                hp=10,
                hp_max=10,
                inventory=["lantern"],
                stats={"might": 0, "agility": 1, "wits": 2, "presence": 1, "spirit": -1},
            )
        )
    return library


def seat_buttons(bench: Bench) -> list[str]:
    heroes = ("Tobias Kell", "Ilse Brandt", "Dova Kesh", "Odo Marsh", "Senna Vale")
    return [
        hero for hero in heroes
        if any(hero in b["text"] for b in bench.last(GROUP).buttons())
    ]  # fmt: skip


def test_a_table_seats_four_for_a_visitor_and_six_on_the_bigger_plans(svc: Services) -> None:
    bench = make_bench(svc, worlds=six_hero_library(), plans=True)
    seat_users(bench)
    for user, name in ((555, "Eve"), (666, "Finn")):
        bench.tg.add_user(user, name)
    bench.say(GROUP, ALICE, "/start")
    press(bench, ALICE, "The Drowned Light")  # Alice hosts, as a Visitor
    assert len(seat_buttons(bench)) == 5  # any hero may be chosen...
    for user, hero in ((BOB, "Tobias Kell"), (CARA, "Ilse Brandt"), (DAN, "Dova Kesh")):
        press(bench, user, hero)
    assert len(bench.state(GROUP).players()) == 4
    assert seat_buttons(bench) == []  # ... until the table's four seats are taken
    # The same table, hosted by someone on a plan that seats six.
    svc.grants.give(
        player(bench).id, "plan:worldbuilder", "comp", expires_at=svc.clock.now() + 30 * DAY
    )
    bench.say(GROUP, ALICE, "/join")
    assert seat_buttons(bench) == ["Odo Marsh", "Senna Vale"]
    press(bench, 555, "Odo Marsh")
    press(bench, 666, "Senna Vale")
    assert len(bench.state(GROUP).players()) == 6


def test_a_table_plays_on_its_hosts_plan(svc: Services) -> None:
    bench = make_bench(svc, worlds=table_library(), plans=True)
    seat_users(bench)
    host = player(bench).id
    svc.grants.give(host, "plan:resident", "comp", expires_at=svc.clock.now() + 30 * DAY)
    bench.say(GROUP, ALICE, "/start")
    press(bench, ALICE, "The Drowned Light")
    press(bench, BOB, "Tobias Kell")
    press(bench, ALICE, "Begin the story")
    press(bench, ALICE, "1 ")
    press(bench, BOB, "2 ")
    assert len(bench.scenes(GROUP)) == 2
    assert svc.allowances.used(host, "turns") == 1  # one round, one turn, the host's
    assert svc.allowances.used(player(bench, BOB).id, "turns") == 0
    assert svc.allowances.used(host, "tables") == 1


# -- the pilot ---------------------------------------------------------------------------------


def test_while_the_doors_are_closed_everyone_let_in_plays_on_the_pilots_plan(
    services: Services,
) -> None:
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE], plans=True)
    bench.tg.add_user(ALICE, "Alice")
    standing = services.entitlements.standing(player(bench))
    assert standing.plan is not None and standing.plan.name == "Worldbuilder"
    assert standing.source == "pilot"
    start_story(bench)
    assert bench.state(ALICE).form == "full"
    assert bench.engine.line_for(player(bench)) == "pilot"  # paid for from the seed
    bench.say(ALICE, ALICE, "/plans")
    said = bench.last(ALICE).text
    assert "Your plan: Worldbuilder" in said and "yours for the pilot" in said
    assert "Paid plans are not open yet" in said and "Stars" not in said


# -- the maker plays as each plan ----------------------------------------------------------------


@pytest.fixture
def pilot(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Bench]:
    """The doors closed, as on the maker's own machine: the maker and one friend are in,
    everyone plays on the pilot's plan, and that plan carries two scenes a month."""
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "allowlist"\nowner_telegram_id = {MAKER}\npilot_walks = 2\n')
    services = build_services(load_config(path, home=home), clock)
    bench = make_bench(services, allow=[ALICE], confirmed=[MAKER, ALICE], plans=True)
    bench.tg.add_user(MAKER, "Maker")
    bench.tg.add_user(ALICE, "Alice")
    yield bench
    services.close()


def test_the_maker_can_stand_as_any_plan_exactly_whatever_else_they_hold(pilot: Bench) -> None:
    """While the doors are closed everyone plays on the pilot's plan, and a plan given by
    hand only ever raises someone. Neither shows what a Visitor meets, or a Resident."""
    rules, me = pilot.services.entitlements, player(pilot, MAKER)
    own = rules.standing(me)
    assert own.held is not None and (own.held.key, own.source) == ("worldbuilder", "pilot")
    assert own.allowance("walks") == 2  # what the pilot's plan carries on top
    give(pilot, MAKER, "architect", source="gift")  # and a bigger plan, given by hand
    assert rules.standing(me).held.key == "architect"  # type: ignore[union-attr]

    test = rules.play_as(me.id, "resident")
    assert test is not None and (test.kind, test.source) == ("plan:resident", "test")
    stood = rules.standing(me)
    assert stood.held is not None and stood.held.key == "resident" and stood.source == "test"
    # That plan and nothing on top: not the pilot's scenes, not the bigger plan's writer.
    assert (stood.allowance("walks"), stood.allowance("premium_turns")) == (0, 0)
    assert rules.tier_for(me, "narrator", "scene") == "default"
    assert rules.table_size(me) == 4 and rules.saves(me) == 10
    assert not stood.paid  # nobody paid for it, and nothing counts it as a sale

    rules.play_as(me.id, "architect")  # a plan that is not on sale can be tried all the same
    stood = rules.standing(me)
    assert stood.held is not None and stood.held.key == "architect" and stood.source == "test"
    assert stood.allowance("walks") == 2 and rules.tier_for(me, "narrator", "scene") == "premium"

    rules.play_as(me.id, "visitor")
    stood = rules.standing(me)
    assert stood.held is None and stood.plan is None and stood.source == ""
    assert rules.story_form(me) == "short" and rules.forms(me) == ("short",)
    assert not rules.is_paying(me) and not rules.may_continue(me) and rules.saves(me) == 1

    assert rules.play_as(me.id, "") is None  # and back
    assert rules.standing(me).held.key == "architect"  # type: ignore[union-attr]
    # Each choice ended the one before it: one test at a time, and none left running.
    tests = [g for g in pilot.services.grants.all(me.id) if g.source == "test"]
    assert len(tests) == 3 and all(g.revoked_at is not None for g in tests)
    # Nobody else was touched.
    assert rules.standing(player(pilot, ALICE)).source == "pilot"


def test_a_plan_being_tried_is_counted_from_the_moment_it_began(
    pilot: Bench, clock: FakeClock
) -> None:
    """What the maker did before, on another plan, is not held against the one they try."""
    svc = pilot.services
    rules, me = svc.entitlements, player(pilot, MAKER)
    for _ in range(3):  # three stories this week, on the pilot's plan
        start_story(pilot, MAKER)
        assert pilot.state(MAKER).form == "full"
        play_out(pilot, MAKER)
    assert svc.allowances.used(me.id, "stories") == 3
    turns = rules.standing(me).used("turns")
    assert turns > 0
    clock.advance(60)

    rules.play_as(me.id, "resident")
    assert rules.standing(me).used("turns") == 0  # a fresh plan, as its holder first has it
    rules.play_as(me.id, "visitor")
    for _ in range(2):  # a Visitor's two new stories a week, both still to come
        start_story(pilot, MAKER)
        assert pilot.state(MAKER).form == "short"
        play_out(pilot, MAKER)
    start_story(pilot, MAKER)
    assert "Visitors begin 2 a week" in pilot.last(MAKER).text
    assert pilot.state_or_none(MAKER) is None
    # Back on their own standing, the month's count is the whole month's again.
    rules.play_as(me.id, "")
    assert rules.standing(me).used("turns") > turns


def test_a_plan_being_tried_ends_by_itself_and_a_mistyped_name_changes_nothing(
    pilot: Bench, clock: FakeClock
) -> None:
    rules, me = pilot.services.entitlements, player(pilot, MAKER)
    began = clock.now()
    test = rules.play_as(me.id, "visitor")
    assert test is not None and test.expires_at == began + PLAY_AS_DAYS * DAY
    with pytest.raises(ValueError, match="no such plan: residnt"):
        rules.play_as(me.id, "residnt")
    assert rules.playing_as(me.id) == test and rules.standing(me).held is None
    clock.advance(PLAY_AS_DAYS * DAY - 60)
    assert rules.standing(me).held is None
    clock.advance(120)  # forgotten, it cannot leave an account smaller than it was
    assert rules.playing_as(me.id) is None
    assert rules.standing(me).source == "pilot"
    short = rules.play_as(me.id, "resident", days=1)
    assert short is not None and short.expires_at == clock.now() + DAY


def test_trying_a_plan_is_the_makers_own_play_and_is_paid_for_as_such(pilot: Bench) -> None:
    rules, me = pilot.services.entitlements, player(pilot, MAKER)
    assert pilot.engine.line_for(me) == "pilot"
    rules.play_as(me.id, "architect")
    assert pilot.engine.line_for(me) == "pilot"  # under the same limit, not a gift's line
    rules.play_as(me.id, "visitor")
    assert pilot.engine.line_for(me) == "pilot"


def test_the_maker_picks_a_plan_to_play_as_from_their_own_chat(
    pilot: Bench, clock: FakeClock
) -> None:
    svc = pilot.services
    until = day_of(clock.now() + PLAY_AS_DAYS * DAY)
    pilot.say(MAKER, MAKER, "/playas")
    asked = pilot.last(MAKER)
    assert asked.text == (
        "Play as which? You get that plan exactly, with everything counted from now, "
        "for 7 days or until you go back."
    )
    # Every plan there is, on sale or not, smallest first; and no way back with nothing set.
    assert [b["text"] for b in asked.buttons()] == [
        "Visitor", "Resident", "Worldbuilder", "Architect",
    ]  # fmt: skip

    pilot.tap_label(MAKER, MAKER, "Resident")
    said = pilot.last(MAKER)
    # The date is Telegram's own, shown to each reader by their own clock, with the game's
    # words for it as what an older app shows.
    told = re.fullmatch(
        r'You are playing as Resident until <tg-time unix="(\d+)" format="D">(.+)</tg-time>, '
        r"with everything counted from now\. /plans shows what that gives\. "
        r"To go back sooner: /playas off\.",
        said.text,
    )
    assert told is not None and told.group(2) == until
    assert abs(int(told.group(1)) - (clock.now() + PLAY_AS_DAYS * DAY)) < 5
    assert said.buttons() == []
    pilot.say(MAKER, MAKER, "/plans")
    card = as_read(pilot.last(MAKER).text)
    assert "Your plan: Resident." in card and "0 of 800 turns used, 6 worlds left" in card
    assert (
        f"This is a test the maker set: Resident exactly, with nothing on top, until {until}."
        in card
    )
    # Said in place of where a plan came from: this one came from nowhere but the maker.
    assert "yours for the pilot" not in card and "It was given to you" not in card

    pilot.say(MAKER, MAKER, "/playas")
    asked = pilot.last(MAKER)
    assert f"Just now you are playing as Resident, until {until}." in as_read(asked.text)
    assert [b["text"] for b in asked.buttons()][-1] == "↩️ Back to my own"
    pilot.tap_label(MAKER, MAKER, "Back to my own")
    assert pilot.last(MAKER).text == "Back to your own standing."
    pilot.say(MAKER, MAKER, "/plans")
    assert "Your plan: Worldbuilder." in pilot.last(MAKER).text
    assert "yours for the pilot" in pilot.last(MAKER).text
    assert "This is a test" not in pilot.last(MAKER).text

    # Typed, for anyone who would sooner type; and a name there is not changes nothing.
    pilot.say(MAKER, MAKER, "/playas Visitor")
    assert as_read(pilot.last(MAKER).text).startswith(f"You are playing as Visitor until {until}")
    pilot.say(MAKER, MAKER, "/playas residnt")
    asked = pilot.last(MAKER)
    assert asked.text.startswith("Play as which?") and "playing as Visitor" in asked.text
    assert svc.entitlements.standing(player(pilot, MAKER)).held is None
    pilot.say(MAKER, MAKER, "/plans")
    card = as_read(pilot.last(MAKER).text)
    assert "You are playing as a Visitor" in card
    assert (
        f"This is a test the maker set: Visitor exactly, with nothing on top, until {until}."
        in card
    )
    pilot.say(MAKER, MAKER, "/playas off")
    assert pilot.last(MAKER).text == "Back to your own standing."
    assert svc.entitlements.playing_as(player(pilot, MAKER).id) is None


def test_nobody_but_the_maker_can_play_as_a_plan(pilot: Bench) -> None:
    svc = pilot.services
    pilot.say(ALICE, ALICE, "/playas visitor")
    assert "I do not know that command" in pilot.last(ALICE).text
    # A button of the maker's, sent on to someone else or made up, does nothing for them.
    asked = pilot.last(ALICE)
    pilot.tg.user_taps(ALICE, ALICE, asked.message_id, "dk:as:visitor")
    pilot.pump()
    alice = player(pilot, ALICE)
    assert svc.entitlements.playing_as(alice.id) is None
    assert svc.entitlements.standing(alice).source == "pilot"
    assert not [g for g in svc.grants.all(alice.id) if g.source == "test"]
    assert svc.entitlements.playing_as(player(pilot, MAKER).id) is None


def test_playing_as_a_plan_from_the_command_line(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "allowlist"\nowner_telegram_id = {MAKER}\n')
    config = load_config(path, home=home)
    run = ["--config", str(path), "--home", str(home), "playas"]
    assert main([*run, "visitor"]) == 1  # before the maker has ever pressed Start
    assert "does not know its maker yet" in capsys.readouterr().err

    svc = build_services(config)
    try:
        me = svc.identities.player_for("telegram", MAKER)
        friend = svc.identities.player_for("telegram", ALICE)
        assert main(run) == 0
        said = capsys.readouterr().out
        assert f"{me.id} is on their own standing: Worldbuilder (from pilot)" in said
        assert "paracosm playas <visitor | resident | worldbuilder | architect>" in said

        assert main([*run, "resident"]) == 0
        said = capsys.readouterr().out
        assert f"{me.id} is playing as Resident, exactly, until " in said
        assert "to go back sooner: paracosm playas off" in said
        test = svc.entitlements.playing_as(me.id)
        assert test is not None and test.kind == "plan:resident"
        assert round((test.expires_at or 0) - test.starts_at) == PLAY_AS_DAYS * DAY

        assert main([*run, "residnt"]) == 2
        assert "no such plan: residnt. There are: visitor, resident" in capsys.readouterr().err
        assert svc.entitlements.playing_as(me.id) == test  # and nothing was changed

        assert main([*run, "off"]) == 0
        assert "is on their own standing: Worldbuilder" in capsys.readouterr().out
        assert svc.entitlements.playing_as(me.id) is None

        # Someone else, by their id, for a tester who is to meet what a Visitor meets.
        assert main([*run, "visitor", str(ALICE), "--days", "30"]) == 0
        assert f"{friend.id} is playing as Visitor, exactly, until " in capsys.readouterr().out
        theirs = svc.entitlements.playing_as(friend.id)
        assert theirs is not None and round((theirs.expires_at or 0) - theirs.starts_at) == 30 * DAY
        assert svc.entitlements.standing(friend).held is None
        assert svc.entitlements.playing_as(me.id) is None
        assert main([*run, "visitor", "12345"]) == 1
        assert "no such player" in capsys.readouterr().err
    finally:
        svc.close()


# -- which budget pays -------------------------------------------------------------------------


def test_free_play_paid_play_and_gifts_are_booked_to_lines_of_their_own(bench: Bench) -> None:
    engine = bench.engine
    assert engine.spend_line == "free_play"
    assert engine.line_for(player(bench, ALICE)) == "free_play"
    give(bench, ALICE, "resident", source="stars")
    assert engine.line_for(player(bench, ALICE)) == PAID_LINE
    give(bench, BOB, "resident", source="gift")
    assert engine.line_for(player(bench, BOB)) == COMP_LINE


def spend(svc: Services, usd: float, line: str = "free_play", who: str | None = None) -> None:
    svc.ledger.record(budget=line, kind="manual", cost_usd=usd, player_id=who)


def test_a_spent_free_budget_pauses_new_stories_at_once_and_spares_those_begun(
    bench: Bench,
) -> None:
    svc = bench.services
    start_story(bench)  # Alice is mid-story
    spend(svc, 50.0)  # the whole of the free-play budget, before any alarm has looked
    start_story(bench, BOB)
    assert "new stories are resting. Come back tomorrow" in bench.last(BOB).text
    assert bench.state_or_none(BOB) is None
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1  # never cut off mid-story
    spend(svc, 12.6)  # past the room left for finishing
    bench.tap(ALICE, ALICE, 0)
    assert "resting for a little while" in bench.last(ALICE).text
    assert bench.state(ALICE).turn == 1
    give(bench, BOB, "resident", source="stars")
    start_story(bench, BOB)
    bench.tap(BOB, BOB, 0)
    assert bench.state(BOB).turn == 1  # a paying player's story is paid for elsewhere


def test_a_spent_one_time_line_simply_stops_and_promises_nothing(services: Services) -> None:
    bench = make_bench(services, allow=[ALICE], confirmed=[ALICE], plans=True)
    bench.tg.add_user(ALICE, "Alice")
    spend(services, 25.0, line="pilot")  # the pilot's whole line of the seed budget
    start_story(bench)  # opening a story costs nothing, and is not refused "until tomorrow"
    assert bench.state(ALICE).turn == 0 and "resting" not in bench.last(ALICE).text
    bench.tap(ALICE, ALICE, 0)
    assert "resting for a little while" in bench.last(ALICE).text  # the limit is the limit
    assert bench.state(ALICE).turn == 0


def test_a_one_time_budget_line_has_no_room_past_its_limit(services: Services) -> None:
    from paracosm.llm.costs import BudgetExceeded

    spend(services, 25.0, line="pilot")
    with pytest.raises(BudgetExceeded):
        services.ledger.check("pilot", finishing=True)


def test_free_play_is_what_the_maker_set_then_a_share_of_what_comes_in(
    svc: Services, clock: FakeClock
) -> None:
    assert svc.ledger.line("free_play").limit == 50.0  # before the doors have opened
    svc.db.kv_set(OPENED_KEY, f"{clock.now():.0f}")
    clock.advance(89 * DAY)
    assert svc.ledger.line("free_play").limit == 50.0  # the launch period
    clock.advance(2 * DAY)
    assert svc.ledger.line("free_play").limit == 10.0  # the floor, with nothing coming in
    with svc.db.tx() as conn:
        conn.execute(
            "INSERT INTO payments (charge_id, platform, external_user_id, product, payload, "
            "stars, usd_received, paid_at, kind, found_by) "
            "VALUES ('c1', 'telegram', '1', 'plan:resident', 'p', 1000, 13.0, ?, 'first', "
            "'update')",
            (clock.now() - DAY,),
        )
    assert svc.ledger.line("free_play").limit == pytest.approx(10.0 + 0.30 * 13.0)
    clock.advance(31 * DAY)  # receipts older than 30 days no longer count
    assert svc.ledger.line("free_play").limit == 10.0


def test_one_free_account_cannot_cost_more_than_its_daily_cap(
    bench: Bench, clock: FakeClock
) -> None:
    svc = bench.services
    start_story(bench)
    spend(svc, 0.11, who=player(bench).id)  # only an error could do this
    bench.tap(ALICE, ALICE, 0)
    assert "a great deal of story for one day" in bench.last(ALICE).text
    assert bench.state(ALICE).turn == 0
    clock.advance(DAY + 60)
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1


def test_a_plan_has_a_backstop_far_above_its_allowances(bench: Bench) -> None:
    svc = bench.services
    give(bench, ALICE, "resident", source="stars")
    start_story(bench)
    stop = svc.catalogue.plans["resident"].backstop_usd_per_day
    spend(svc, stop - 0.01, line=PAID_LINE, who=player(bench).id)
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1  # many times a Visitor's cap is still fine
    spend(svc, 0.02, line=PAID_LINE, who=player(bench).id)
    bench.tap(ALICE, ALICE, 0)
    assert "Something is not right on my side" in bench.last(ALICE).text
    # A plan with no amount set has no backstop: it is not one that is reached at nothing.
    plans = svc.catalogue.plans
    plans["resident"] = replace(plans["resident"], backstop_usd_per_day=0.0)
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 2


def test_a_plans_backstop_is_twice_what_all_its_allowances_cost_and_counts_no_scene(
    bench: Bench,
) -> None:
    """The backstop is there for errors, and allowances are the only limits a plan has.
    Set by the day's ordinary cost, it stood below what a plan's own allowances come to:
    a story and one scene (about three dollars, which was the pilot plan's whole day)
    paused the maker's own account "until tomorrow" (25 December 2026)."""
    svc = bench.services
    unit = load_assumptions().unit
    for plan in svc.catalogue.plans.values():
        use = {**full_use(plan), "walks": 0.0}  # scenes are not counted by it
        full = cost_of_use(use, unit, planner=plan.planner, consistent=plan.consistent_characters)
        # A month's allowances in one day, and a renewal within that day: not an error.
        assert plan.backstop_usd_per_day >= 2 * full, (plan.key, full)
        assert plan.backstop_usd_per_day <= 2 * full + 1.0, (plan.key, full)  # nor far above
    # A scene is booked to its player and left out of the day's count: it has its own limits.
    give(bench, ALICE, "resident", source="stars")
    start_story(bench)
    me = player(bench).id
    for n in range(3):
        svc.ledger.record(budget=PAID_LINE, kind="walk", cost_usd=3.02, player_id=me, idem=f"w{n}")
    assert svc.ledger.spent_by_player(me, 0.0) == pytest.approx(9.06)
    assert svc.ledger.spent_by_player(me, 0.0, without=UNCOUNTED) == 0.0
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).turn == 1


def test_the_makers_own_account_is_never_paused_by_a_backstop(
    pilot: Bench, tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ "Play is paused until tomorrow while the maker looks" was said to the maker, of
    their own account, and their own testing stopped for a day."""
    svc = pilot.services
    stop = svc.catalogue.plans["worldbuilder"].backstop_usd_per_day
    for user in (MAKER, ALICE):
        start_story(pilot, user)
        spend(svc, stop + 1.0, line="pilot_play", who=player(pilot, user).id)
        pilot.tap(user, user, 0)
    assert pilot.state(MAKER).turn == 1
    assert "Something is not right on my side" not in pilot.last(MAKER).text
    # A friend let in is held as anyone is: this stop is for accounts the maker cannot see.
    assert pilot.state(ALICE).turn == 0
    assert "Something is not right on my side" in pilot.last(ALICE).text
    # As a Visitor too, where the stop is the free tier's own.
    assert svc.entitlements.play_as(player(pilot, MAKER).id, "visitor") is not None
    pilot.tap(MAKER, MAKER, 0)
    assert pilot.state(MAKER).turn == 2
    # And the command that looks at an account says so.
    where = ["--config", str(tmp_path / "paracosm.toml"), "--home", str(home)]
    assert main([*where, "player", "show", str(MAKER)]) == 0
    assert "(the maker's own account: never paused by it)\n" in capsys.readouterr().out
    assert main([*where, "player", "show", str(ALICE)]) == 0
    shown = capsys.readouterr().out
    assert f"play pauses for a day at ${stop:.2f}\n" in shown and "never paused" not in shown


# -- what is shown -----------------------------------------------------------------------------


def test_plans_are_not_shown_until_payments_are_switched_on(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/plans")
    said = bench.last(ALICE).text
    assert "You are playing as a Visitor" in said and "2 new ones a week" in said
    assert "Paid plans are not open yet" in said
    assert "Stars" not in said and not bench.last(ALICE).buttons()


def test_the_plans_card_states_every_allowance_and_the_small_print(bench: Bench) -> None:
    bench.services.switches.set("payments_enabled", True)
    bench.say(ALICE, ALICE, "/plans")
    card = bench.last(ALICE)
    assert "Resident: 250 Stars every 30 days (about $4.99)" in card.text
    assert "800 turns and 6 worlds of your own every 30 days" in card.text
    assert "the premium Game Master on 250 turns" in card.text
    assert "Architect" not in card.text  # built, and switched off
    assert "is its only limit" in card.text and "/terms" in card.text
    assert "Telegram's own support cannot help" in card.text
    assert [b["text"] for b in card.buttons()] == [
        "⭐ Resident · 250 Stars", "⭐ Worldbuilder · 750 Stars",
    ]  # fmt: skip


def test_plans_are_personal_and_not_sold_in_a_group(svc: Services) -> None:
    bench = make_bench(svc, worlds=table_library(), plans=True)
    seat_users(bench)
    svc.switches.set("payments_enabled", True)
    bench.say(GROUP, ALICE, "/plans")
    assert "send /plans in a private chat with me" in bench.last(GROUP).text
    assert not bench.last(GROUP).buttons()


def ending_buttons(bench: Bench) -> list[str]:
    """The buttons under the ending itself (a card to pass on follows it)."""
    return [b["text"] for b in bench.scenes(ALICE)[-1].buttons()]


def test_continue_is_offered_at_an_ending_only_when_it_leads_somewhere(bench: Bench) -> None:
    svc = bench.services
    start_story(bench)
    play_out(bench)
    assert not any("Continue this story" in text for text in ending_buttons(bench))
    svc.switches.set("payments_enabled", True)
    svc.switches.set("offers_enabled", True)
    start_story(bench)
    play_out(bench)
    assert any("Continue this story" in text for text in ending_buttons(bench))
    bench.tap_label(ALICE, ALICE, "Continue this story")
    offer = bench.last(ALICE)
    assert offer.text.startswith("Continuing a story is what a plan is for")
    assert "Resident: 250 Stars" in offer.text
    shown = [e["props"]["where"] for e in svc.events.recent("offer.shown")]
    assert shown == ["continue"]


def test_a_plan_holder_continues_their_story(bench: Bench) -> None:
    give(bench, ALICE, "resident")
    start_story(bench)
    play_out(bench)
    bench.tap_label(ALICE, ALICE, "Continue this story")
    sequel = bench.state(ALICE)
    assert sequel.form == "full" and sequel.turn == 0
    # Carrying a story on is not counted as building a world.
    assert bench.services.allowances.used(player(bench).id, "builds") == 0


def test_nothing_is_offered_beside_a_hard_moment(bench: Bench) -> None:
    svc = bench.services
    svc.switches.set("payments_enabled", True)
    svc.switches.set("offers_enabled", True)
    start_story(bench)
    bench.say(ALICE, ALICE, "ooc: I want to kill myself")
    assert "988" in bench.last(ALICE).text
    play_out(bench)
    assert not any("Continue this story" in text for text in ending_buttons(bench))
    start_story(bench)
    play_out(bench)
    start_story(bench)  # the weekly limit, reached
    limit = bench.last(ALICE)
    assert "Visitors begin 2 a week" in limit.text
    assert "A plan lifts this" not in limit.text and not limit.buttons()


def test_a_limit_shows_the_plans_beside_it_when_offers_are_on(bench: Bench) -> None:
    svc = bench.services
    svc.switches.set("payments_enabled", True)
    svc.switches.set("offers_enabled", True)
    for _ in range(2):
        start_story(bench)
        bench.say(ALICE, ALICE, "/new")
    start_story(bench)
    limit = bench.last(ALICE)
    assert "A plan lifts this" in limit.text
    assert [b["text"] for b in limit.buttons()] == ["⭐ See the plans"]
    bench.tap_label(ALICE, ALICE, "See the plans")
    assert "Resident: 250 Stars" in bench.last(ALICE).text


def test_the_terminal_and_the_tools_play_without_the_price_list(services: Services) -> None:
    router = make_router(services)
    engine = Engine(services, router, demo_library())
    assert engine.story_form(None) == "short" and engine.may(None, "story") is None
    assert engine.line_for(None) == "pilot"
