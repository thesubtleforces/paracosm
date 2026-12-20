"""What an ending leaves behind: a stamp, a keepsake, and a card to pass on to a friend."""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from helpers import Bench, FixedDice, make_bench, make_engine
from paracosm.app import Services, build_services
from paracosm.clock import FakeClock
from paracosm.community.passport import SHARE_PREFIX
from paracosm.config import Config, load_config
from paracosm.game.demo import DEMO_ID
from paracosm.llm.base import FakeLLM, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_opening, fake_plan, fake_planner, fake_referee
from paracosm.terminal import TerminalSession
from test_party import GROUP, begin, press, scene, table_library

ALICE, BOB, CARA, MAKER = 111, 222, 333, 999
BOT = "paracosm_test_bot"


def config_at(tmp_path: Path, home: Path) -> Config:
    path = tmp_path / "paracosm.toml"
    path.write_text(f'[access]\nmode = "open"\nowner_telegram_id = {MAKER}\n')
    return load_config(path, home=home)


@pytest.fixture
def svc(tmp_path: Path, home: Path, clock: FakeClock) -> Iterator[Services]:
    services = build_services(config_at(tmp_path, home), clock)
    yield services
    services.close()


def people(bench: Bench) -> Bench:
    for user, name in ((ALICE, "Alice"), (BOB, "Bob"), (CARA, "Cara"), (MAKER, "The Maker")):
        bench.tg.add_user(user, name)
    return bench


@pytest.fixture
def bench(svc: Services) -> Bench:
    return people(make_bench(svc, confirmed=[ALICE]))


def pid(bench: Bench, user: int) -> str:
    player = bench.services.identities.find_player("telegram", user)
    assert player is not None
    return player.id


def start(bench: Bench, user: int = ALICE) -> None:
    bench.say(user, user, "/start")
    bench.tap_label(user, user, "The Drowned Light")
    bench.answer_who(user, user)  # asked, from a second story on


def play_out(bench: Bench, user: int = ALICE, choice: int = 0) -> None:
    for _ in range(60):
        if bench.state_or_none(user) is None:
            return
        bench.tap(user, user, choice)
    raise AssertionError("the story never ended")


def card(bench: Bench, chat: int = ALICE) -> Any:
    found = [m for m in bench.tg.bot_messages(chat) if m.text.startswith("🎴")]
    assert found, "no card to pass on was sent"
    return found[-1]


def code_on(message: Any) -> str:
    link = next(line for line in message.text.splitlines() if line.startswith("https://t.me/"))
    assert link.startswith(f"https://t.me/{BOT}?start={SHARE_PREFIX}")
    return link.split("start=", 1)[1]


# -- the stamp and the card ----------------------------------------------------------------------


def test_an_ending_stamps_the_passport_and_leaves_a_card_to_pass_on(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    (stamp,) = bench.services.passport.stamps(pid(bench, ALICE))
    assert stamp.world_id == DEMO_ID and stamp.title == "The Drowned Light"
    assert stamp.ending_id in ("mercy", "saved", "wreck") and stamp.endings_total >= 2
    assert stamp.turns == bench.services.events.recent("story.ended")[0]["props"]["turns"]

    made = card(bench)
    ending = bench.scenes(ALICE)[-1]
    assert made.message_id > ending.message_id  # after the ending, never before it
    assert "“The Drowned Light” · finished in" in made.text
    assert f"one of its {stamp.endings_total} endings found" in made.text
    # It gives nothing of the story away: not which ending, and not a word of the scene.
    assert stamp.ending_title not in made.text
    code = code_on(made)
    (button,) = made.buttons()
    assert button["text"] == "📣 Send to a friend"
    sent = parse_qs(urlparse(button["url"]).query)
    assert button["url"].startswith("https://t.me/share/url?")
    assert sent["url"] == [f"https://t.me/{BOT}?start={code}"]
    # In a sentence a friend reads, the count is a word. The card's own line keeps the figure.
    assert sent["text"][0].startswith("I found one of the two endings of “The Drowned Light” in ")
    assert "one of its 2 endings found" in made.text
    assert sent["text"][0].endswith("Which will you find?")
    (event,) = bench.services.events.recent("share.card_made")
    assert event["props"] == {"world": DEMO_ID} and event["player_id"] == pid(bench, ALICE)
    # The ending's own buttons still work with the card below them.
    bench.tap_label(ALICE, ALICE, "Tell another story")
    assert "One story is ready" in bench.last(ALICE).text


def test_the_same_story_finished_twice_makes_the_same_code(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    first = code_on(card(bench))
    start(bench)
    play_out(bench)
    assert code_on(card(bench)) == first
    assert len(bench.services.passport.stamps(pid(bench, ALICE))) == 2
    assert bench.services.events.count("share.card_made") == 2


def test_a_friend_who_opens_the_card_lands_on_that_story(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    code = code_on(card(bench))

    bench.say(BOB, BOB, f"/start {code}")
    opened = bench.last(BOB)
    assert "A friend sent you this story: The Drowned Light." in opened.text
    assert [b["text"] for b in opened.buttons()] == ["▶️ Begin The Drowned Light (I am 18 or over)"]
    bench.tap(BOB, BOB, 0)
    assert bench.state(BOB).title == "The Drowned Light"
    bob = bench.services.identities.find_player("telegram", BOB)
    assert bob is not None and bob.source == code  # where this player came from
    (used,) = bench.services.events.recent("share.start_code_used")
    assert used["props"] == {"kind": "card", "world": DEMO_ID, "own": False}
    assert used["player_id"] == bob.id

    # Someone who has played before is not asked their age again. Having finished a
    # story, they are asked who they will be this time, and then they are in.
    bench.say(ALICE, ALICE, f"/start {code}")
    assert bench.last(ALICE).text.startswith("🎭 Who will you be?\nThe Drowned Light")
    assert bench.answer_who(ALICE, ALICE)
    assert bench.state(ALICE).turn == 0 and "Rain comes sideways" in bench.scenes(ALICE)[-1].text
    assert bench.services.events.recent("share.start_code_used")[0]["props"]["own"] is True


@pytest.mark.parametrize("word", ["x-dec12", "inv-notacode", "s_zzzzzzzz", "no-such-world"])
def test_a_word_that_only_says_where_someone_came_from_opens_the_shelf(
    bench: Bench, word: str
) -> None:
    bench.say(BOB, BOB, f"/start {word}")
    shelf = bench.last(BOB)
    assert "There you are. I'm the Game Master: an AI, which you should know." in shelf.text
    assert "not on the shelf" not in shelf.text and "The Drowned Light" in shelf.text
    bob = bench.services.identities.find_player("telegram", BOB)
    assert bob is not None and bob.source == word
    assert bench.services.events.count("share.start_code_used") == 0


def test_a_card_for_a_story_in_progress_does_not_end_it(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    code = code_on(card(bench))
    start(bench, BOB)
    bench.tap(BOB, BOB, 0)
    bench.say(BOB, BOB, f"/start {code}")
    assert "You were in the middle of The Drowned Light" in bench.last(BOB).text
    assert bench.state(BOB).turn == 1


# -- keepsakes -----------------------------------------------------------------------------------


def finder(item: str, on_turn: int = 2) -> FakeLLM:
    """A narrator who hands the hero something on one turn of the story."""

    def narrator(request: LLMRequest) -> dict[str, Any]:
        scene = fake_narrator(request)
        if int(request.meta["context"].get("turn") or 0) == on_turn:
            scene["item_gained"] = item
        return scene

    return FakeLLM({"referee": fake_referee, "narrator": narrator, "planner": fake_planner})


def test_what_a_hero_picked_up_is_kept_and_goes_into_the_next_story(svc: Services) -> None:
    model = finder("the keeper's brass key")
    bench = people(
        make_bench(svc, confirmed=[ALICE], models={"fake": model}, worlds=table_library())
    )
    start(bench)
    play_out(bench)
    (stamp,) = bench.services.passport.stamps(pid(bench, ALICE))
    assert stamp.keepsake == "the keeper's brass key"

    start(bench)
    opening = bench.scenes(ALICE)[-1]
    # Said as what it is: a thing in the new hero's pack, and where it is from.
    assert (
        "In your pack: the keeper's brass key, your keepsake from The Drowned Light."
        in opening.text
    )
    hero = bench.state(ALICE).seats[0]
    assert hero.inventory[-1] == "the keeper's brass key"
    # Choosing a different hero does not leave it behind.
    bench.tap_label(ALICE, ALICE, "Play someone else")
    bench.tap(ALICE, ALICE, 1)
    assert bench.state(ALICE).seats[0].inventory[-1] == "the keeper's brass key"


def test_a_keepsake_carried_in_is_not_the_keepsake_of_the_story_it_was_carried_into(
    svc: Services,
) -> None:
    bench = people(make_bench(svc, confirmed=[ALICE]))
    svc.identities.player_for("telegram", ALICE)
    svc.passport.stamp(pid(bench, ALICE), world_id="custom-1", title="An Older Tale",
                       keepsake="a glass eye")  # fmt: skip
    start(bench)
    kit = list(bench.state(ALICE).seats[0].inventory)
    assert kit[-1] == "a glass eye" and len(kit) > 1
    play_out(bench)
    newest = bench.services.passport.stamps(pid(bench, ALICE))[0]
    # Nothing was picked up, so what is kept is what the hero carried through it all.
    assert newest.title == "The Drowned Light" and newest.keepsake == kit[-2]


def test_the_passport_lists_endings_found_and_what_was_kept(svc: Services) -> None:
    bench = people(make_bench(svc, confirmed=[ALICE], models={"fake": finder("a storm glass")}))
    bench.say(ALICE, ALICE, "/passport")
    assert bench.last(ALICE).text.startswith("Your passport is empty.")
    start(bench)
    play_out(bench)
    bench.say(ALICE, ALICE, "/passport")
    page = bench.last(ALICE)
    total = bench.services.passport.stamps(pid(bench, ALICE))[0].endings_total
    assert page.text.startswith("🛂 Your passport")
    assert f"  • The Drowned Light: 1 of {total}" in page.text
    assert "What you kept, one thing from each story you finish:" in page.text
    assert "  • a storm glass, from The Drowned Light" in page.text
    # The card ends on a whole sentence: a screen that shows it without its buttons used
    # to end on a colon with nothing after it. Which endings are left is said nowhere.
    assert page.text.endswith("A story told again can end another way.")
    assert [b["text"] for b in page.buttons()] == ["🔁 Tell The Drowned Light again"]
    bench.tap(ALICE, ALICE, 0)
    # Going back for another ending, they are asked who they will be this time...
    assert bench.last(ALICE).text.startswith("🎭 Who will you be?")
    bench.tap_label(ALICE, ALICE, "Tobias Kell")
    again = bench.state(ALICE)
    assert again.turn == 0 and again.seats[0].name == "Tobias Kell"  # ...and play it again
    bench.say(ALICE, ALICE, "/me")
    assert "/passport" in bench.last(ALICE).text


def test_a_story_told_anew_counts_only_the_endings_it_has_today(svc: Services) -> None:
    """A story's plan is written again now and then, and its endings change with it. An
    ending found before stays in the passport. The count of endings found, which is what
    brings a player back, is of the endings the story has today."""
    bench = people(make_bench(svc, confirmed=[ALICE]))
    start(bench)  # so that there is someone to stamp
    book = bench.services.passport
    who = pid(bench, ALICE)
    today = bench.engine.worlds.endings_today()
    has = sorted(today[DEMO_ID])
    assert len(has) >= 2

    def stamp(ending_id: str, world_id: str = DEMO_ID, total: int = 3) -> None:
        book.stamp(who, world_id=world_id, title="The Drowned Light", ending_id=ending_id,
                   ending_title=ending_id, endings_total=total)  # fmt: skip

    stamp("an_ending_of_last_year")
    stamp("another_of_last_year")
    # Counted as they always were where nobody says what the story has today...
    (old,) = book.gallery(who)
    assert (old.found, old.total, old.times) == (2, 3, 2)
    # ...and against today's endings where somebody does: none of them is found.
    (shelf,) = book.gallery(who, today)
    assert (shelf.found, shelf.total, shelf.times) == (0, len(has), 2)
    assert book.found(who, DEMO_ID) == {"an_ending_of_last_year", "another_of_last_year"}

    bench.say(ALICE, ALICE, "/passport")
    page = bench.last(ALICE)
    anew = f"told anew since you finished it, with {len(has)} endings to find"
    assert f"  • The Drowned Light: {anew}" in page.text
    # It is offered again: there are endings here that were never reached.
    assert page.text.endswith("A story told again can end another way.")
    assert [b["text"] for b in page.buttons()] == ["🔁 Tell The Drowned Light again"]

    # One of today's found, and then all of them, however many of last year's there are.
    stamp(has[0])
    (shelf,) = book.gallery(who, today)
    assert (shelf.found, shelf.total) == (1, len(has))
    bench.say(ALICE, ALICE, "/passport")
    assert f"  • The Drowned Light: 1 of {len(has)}" in bench.last(ALICE).text
    for ending_id in has:
        stamp(ending_id)
    (shelf,) = book.gallery(who, today)
    assert (shelf.found, shelf.total) == (len(has), len(has))
    bench.say(ALICE, ALICE, "/passport")
    page = bench.last(ALICE)
    assert f"  • The Drowned Light: {len(has)} of {len(has)}" in page.text
    assert "There are endings here you have not found:" not in page.text and not page.buttons()

    # A story that is on no shelf is counted as it always was: by what was stamped.
    stamp("home", world_id="w_own", total=1)
    own = next(s for s in book.gallery(who, today) if s.world_id == "w_own")
    assert (own.found, own.total) == (1, 1)


# -- a story of the player's own -----------------------------------------------------------------


def test_a_story_a_player_built_is_carded_without_opening_it_to_anyone(bench: Bench) -> None:
    bench.say(ALICE, ALICE, "/build a lighthouse keeper who hears the sea talking")
    title = bench.state(ALICE).title
    play_out(bench)
    made = card(bench)
    assert f"“{title}” · built from a player's own idea" in made.text
    assert "they can build a world of their own" in made.text
    code = code_on(made)
    (event,) = bench.services.events.recent("share.card_made")
    assert event["props"] == {"world": "custom"}  # never the story's own id or name

    bench.say(BOB, BOB, f"/start {code}")
    shelf = bench.last(BOB)
    assert "A friend finished a story they built themselves here." in shelf.text
    assert title not in shelf.text and "🖋 Build your own world" in [
        b["text"] for b in shelf.buttons()
    ]


def test_a_story_built_on_someone_elses_property_is_never_named_on_its_card(svc: Services) -> None:
    def planner(request: LLMRequest) -> dict[str, Any]:
        if request.meta["context"].get("kind") != "opening":
            return fake_plan(request)
        return {**fake_opening(request), "inspired_by": "Moonbase Zebra"}

    model = FakeLLM({"referee": fake_referee, "narrator": fake_narrator, "planner": planner})
    bench = people(make_bench(svc, confirmed=[ALICE], models={"fake": model}))
    bench.say(ALICE, ALICE, "/build something like Moonbase Zebra but with dragons")
    title = bench.state(ALICE).title
    assert bench.state(ALICE).notes.get("inspired") == 1
    play_out(bench)
    made = card(bench)
    assert made.text.splitlines()[1].startswith("A story built from a player's own idea")
    (button,) = made.buttons()
    for words in (made.text, button["url"]):
        assert title not in words and "Moonbase" not in words and "Zebra" not in words
    # The player's own passport still calls their story by its name.
    bench.say(ALICE, ALICE, "/passport")
    assert f"  • {title}" in bench.last(ALICE).text


# -- tables, terminals, and leaving --------------------------------------------------------------


def test_at_a_table_everyone_is_stamped_and_the_table_gets_one_card(svc: Services) -> None:
    bench = people(make_bench(svc, allow=[GROUP], worlds=table_library()))
    bench.tg.add_group(GROUP, "The Table")
    begin(bench, BOB, CARA)
    rounds = 0
    while bench.state_or_none(GROUP) is not None:
        rounds += 1
        assert rounds <= 13
        for index, user in enumerate((ALICE, BOB, CARA)):
            buttons = [b for b in scene(bench).buttons() if b["text"][:1].isdigit()]
            press(bench, user, buttons[(rounds + index) % len(buttons)]["text"])
    kept = set()
    for user in (ALICE, BOB, CARA):
        (stamp,) = bench.services.passport.stamps(pid(bench, user))
        assert stamp.world_id == DEMO_ID and stamp.keepsake
        kept.add(stamp.keepsake)
    assert len(kept) == 3  # each keeps what their own hero carried
    cards = [m for m in bench.tg.bot_messages(GROUP) if m.text.startswith("🎴")]
    assert len(cards) == 1 and bench.services.events.count("share.card_made") == 1
    assert bench.services.events.recent("share.card_made")[0]["player_id"] == pid(bench, ALICE)
    # The table's own buttons are still the ones that answer.
    press(bench, CARA, "Tell another story")
    assert "whoever chooses it is the host" in bench.last(GROUP).text


def test_in_a_terminal_there_is_a_stamp_and_no_card(services: Services) -> None:
    engine = make_engine(services, dice=FixedDice(seed=4))
    session = TerminalSession(services, engine, io.StringIO())
    session.start(DEMO_ID)
    for _ in range(60):
        if session.ended():
            break
        session.send("1")
    assert session.ended()
    stamps = services.db.query("SELECT * FROM stamps")
    assert len(stamps) == 1 and services.events.count("share.card_made") == 0


def test_a_crash_after_the_ending_still_makes_one_stamp_and_one_card(svc: Services) -> None:
    bench = people(make_bench(svc, confirmed=[ALICE]))
    start(bench)
    crashed: list[str] = []

    class Crash(BaseException):
        """The process dies here."""

    def die(step: str) -> None:
        # The ending has been shown, and nothing that follows it has been done yet.
        if step == "shown" and not crashed and bench.state_or_none(ALICE) is None:
            crashed.append(step)
            raise Crash(step)

    bench.engine.checkpoint = die
    for _ in range(60):
        if crashed:
            break
        bench.tg.tap_button(ALICE, ALICE, 0)
        bench.poller.poll_once(timeout=0)
        assert bench.services.queues.join(timeout=20)
    assert crashed and bench.services.db.query("SELECT * FROM stamps") == []

    revived = bench.restart()
    revived.engine.recover()
    revived.poller.replay_pending()
    revived.pump()
    assert revived.state_or_none(ALICE) is None
    assert len(revived.services.passport.stamps(pid(revived, ALICE))) == 1
    assert len([m for m in revived.tg.bot_messages(ALICE) if m.text.startswith("🎴")]) == 1
    assert revived.services.events.count("share.card_made") == 1
    player = revived.services.identities.find_player("telegram", ALICE)
    assert player is not None and player.stories_finished == 1
    # And asking for the ending's afterthoughts again changes nothing.
    revived.engine.recover()
    revived.pump()
    assert len(revived.services.passport.stamps(pid(revived, ALICE))) == 1
    assert len([m for m in revived.tg.bot_messages(ALICE) if m.text.startswith("🎴")]) == 1


def test_deleting_an_account_takes_its_stamps_and_leaves_the_card_working(bench: Bench) -> None:
    start(bench)
    play_out(bench)
    code = code_on(card(bench))
    old = pid(bench, ALICE)
    bench.say(ALICE, ALICE, "/deletemydata")
    bench.tap(ALICE, ALICE, 0)
    bench.run_jobs()
    db = bench.services.db
    assert db.query("SELECT * FROM stamps") == []
    (share,) = db.query("SELECT * FROM shares")
    assert share["player_id"] is None and share["code"] == code
    for table in ("stamps", "shares"):
        rows = db.query(f"SELECT * FROM {table}")
        assert all(old not in str(tuple(row)) for row in rows)
    # A friend holding the card can still open the story.
    bench.say(BOB, BOB, f"/start {code}")
    assert "A friend sent you this story: The Drowned Light." in bench.last(BOB).text
