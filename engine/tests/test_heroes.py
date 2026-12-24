"""Who is played: the button that begins a story from the shelf may say which hero."""

from __future__ import annotations

import pytest

from helpers import Bench, FixedDice, make_bench
from paracosm.app import Services
from paracosm.core.actions import make_callback, parse_callback, start_key, start_of
from paracosm.game.demo import DEMO_ID, demo_spine, demo_world
from paracosm.game.worlds import WorldLibrary
from paracosm.media.prompts import (
    AT_REST,
    CLOSE,
    FRAMED,
    FULL,
    NEVER,
    PORTRAIT,
    portrait_prompt,
)
from paracosm.media.styles import HOUSE, PAINTED, SKIN, painted, styled
from paracosm.paths import WORLDS_DIR
from paracosm.tools.starterart import MAX_FACES, face_file
from test_party import GROUP, seat_users, table_library

ALICE = 111


def test_a_start_button_names_its_story_and_may_name_who_is_played() -> None:
    # A story's own button on the shelf names nobody: it is what it always was.
    assert start_key("silent-bell") == "start:silent-bell"
    assert start_of("start:silent-bell") == ("silent-bell", None)
    # A hero's button always names them, the first as much as any other: so that "the
    # first, chosen" is never taken for "nobody chosen yet".
    assert start_key("silent-bell", 0) == "start:silent-bell:0"
    assert start_key("silent-bell", 3) == "start:silent-bell:3"
    assert start_of("start:silent-bell:0") == ("silent-bell", 0)
    assert start_of("start:silent-bell:3") == ("silent-bell", 3)
    for who in range(9):
        assert start_of(start_key("six-lights-below", who)) == ("six-lights-below", who)
    # The longest name a story may have still fits a button with someone named on it.
    data = make_callback(1, 0, start_key("w" * 40, 8))
    assert len(data) <= 64 and parse_callback(data) == (1, 0, f"start:{'w' * 40}:8")


@pytest.mark.parametrize("junk", ["x", "", "-1", "1.5", "999", "2:3", " 2"])
def test_anything_after_the_story_that_is_not_a_place_in_its_cast_names_nobody(
    junk: str,
) -> None:
    assert start_of(f"start:karrow-ford:{junk}") == ("karrow-ford", None)


def test_a_chat_still_begins_a_story_in_one_tap_as_its_first_hero(services: Services) -> None:
    bench = make_bench(services, allow=[ALICE], dice=FixedDice([15] * 20))
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    shelf = bench.last(ALICE)
    (story,) = [b for b in shelf.buttons() if "The Drowned Light" in b["text"]]
    assert parse_callback(story["callback_data"]) == (1, 0, f"start:{DEMO_ID}")
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).seats[0].name == "Mira Voss"


def finish(bench: Bench, user: int = ALICE) -> None:
    """Tap the first thing offered until the story in hand has ended."""
    for _ in range(60):
        if bench.state_or_none(user) is None:
            return
        bench.tap(user, user, 0)
    raise AssertionError("the story never ended")


def test_from_a_second_story_on_a_chat_asks_who_will_be_played(services: Services) -> None:
    """A first story begins in one tap, so that nothing stands between a stranger and
    their first scene. Once someone has finished one, the next asks who they will be:
    playing again as someone else is a reason to go back for another ending."""
    bench = make_bench(services, allow=[ALICE], dice=FixedDice([15] * 400))
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    assert bench.state(ALICE).seats[0].name == "Mira Voss"  # a first story: one tap
    finish(bench)
    player = services.identities.find_player("telegram", ALICE)
    assert player is not None and player.stories_finished == 1

    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    asked = bench.last(ALICE)
    assert asked.text.splitlines() == [
        "🎭 Who will you be?",
        "The Drowned Light",
        "",
        "Two people it could happen to. The story is the same; what comes easily is not.",
        "",
        # What each is best at, and what that is in plain words.
        "• Mira Voss, the keeper's apprentice. Best at Wits: sharp eyes, quick thinking.",
        "• Tobias Kell, a pilot off the harbour boats. Best at Might: strength and force.",
        # And how to be neither of them (tests/test_own_hero.py).
        "",
        "Or play someone of your own. Tell me about them: /hero",
    ]
    names = [(b["text"], parse_callback(b["callback_data"])) for b in asked.buttons()]
    assert names == [
        ("🎭 Mira Voss", (1, 0, f"start:{DEMO_ID}:0")),
        ("🎭 Tobias Kell", (1, 0, f"start:{DEMO_ID}:1")),
    ]
    assert bench.state_or_none(ALICE) is None  # nothing has begun: it was a question

    bench.tap_label(ALICE, ALICE, "Tobias Kell")
    opened = bench.scenes(ALICE)[-1]
    assert "You are Tobias Kell, a pilot off the harbour boats." in opened.text
    assert bench.state(ALICE).seats[0].name == "Tobias Kell" and bench.state(ALICE).turn == 0


def test_a_story_with_one_to_play_never_asks(services: Services) -> None:
    world = demo_world()
    world.cast = world.cast[:1]
    library = WorldLibrary()
    library.add(world, demo_spine())
    bench = make_bench(services, allow=[ALICE], worlds=library, dice=FixedDice([15] * 400))
    bench.tg.add_user(ALICE, "Alice")
    for _ in range(2):  # a first story, and a second
        bench.say(ALICE, ALICE, "/start")
        bench.tap_label(ALICE, ALICE, "The Drowned Light")
        assert bench.state(ALICE).seats[0].name == "Mira Voss" and bench.state(ALICE).turn == 0
        finish(bench)


def test_a_chats_button_that_names_a_hero_begins_as_them_too(services: Services) -> None:
    """A stranger's first story names nobody. If a button that names someone arrives all
    the same, it means what it says."""
    bench = make_bench(services, allow=[ALICE], dice=FixedDice([15] * 20))
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    shelf = bench.last(ALICE)
    bench.tg.user_taps(ALICE, ALICE, shelf.message_id, make_callback(1, 0, start_key(DEMO_ID, 1)))
    bench.pump()
    assert bench.state(ALICE).seats[0].name == "Tobias Kell"


def test_at_a_table_a_button_that_names_a_hero_still_opens_the_story(services: Services) -> None:
    """At a table each player takes a seat: who is played is never the button's to say.
    A button that names someone all the same opens the same table."""
    bench = make_bench(services, allow=[GROUP], worlds=table_library())
    seat_users(bench)
    bench.say(GROUP, ALICE, "/start")
    shelf = bench.last(GROUP)
    bench.tg.user_taps(GROUP, ALICE, shelf.message_id, make_callback(1, 0, start_key(DEMO_ID, 2)))
    bench.pump()
    lobby = bench.last(GROUP)
    assert lobby.text.startswith("🗼 The Drowned Light") and "By taking a seat" in lobby.text
    # The host sits as the first hero, as ever, and the one the button named is still free.
    seats = [b["text"] for b in lobby.buttons() if b["text"].startswith("🎭")]
    assert seats == ["🎭 Join as Tobias Kell", "🎭 Join as Ilse Brandt", "🎭 Join as Dova Kesh"]
    assert bench.state(GROUP).seats[0].name == "Mira Voss"


def test_every_starter_hero_ships_with_a_face_and_nobody_else_does() -> None:
    """Drawn once by the maker and kept beside the story, as its opening picture is, so
    that showing them costs nothing however many players there are."""
    library = WorldLibrary()
    assert library.load(WORLDS_DIR) == 8
    for world in library.all():
        assert 2 <= len(world.cast) <= MAX_FACES, world.id
        for n, hero in enumerate(world.cast):
            face = WORLDS_DIR / world.id / face_file(n)
            assert face.is_file(), f"{world.id}: {hero.name} has no face"
            data = face.read_bytes()
            assert data[:3] == b"\xff\xd8\xff" and 15_000 < len(data) < 120_000, face
        kept = sorted(p.name for p in (WORLDS_DIR / world.id).glob("hero-*.jpg"))
        assert kept == [face_file(n) for n in range(len(world.cast))], world.id
    assert (face_file(0), face_file(8)) == ("hero-1.jpg", "hero-9.jpg")


def test_a_face_is_asked_for_close_and_of_an_adult() -> None:
    """A look often says what someone wears on their feet or carries at their belt, and a
    model shown that drew the whole figure, small: twice in the first thirty-six faces,
    and one of them, a "small woman", came back looking like a child."""
    style = styled("gouache", "alpine blues and lantern gold")
    asked = portrait_prompt(style, "a small, unhurried woman in rubber boots, keys at her belt")
    assert asked == (
        f"{HOUSE['gouache']}. The palette leans to alpine blues and lantern gold. {PORTRAIT}: "
        f"a small, unhurried woman in rubber boots, keys at her belt. {FRAMED} {AT_REST} {SKIN} "
        f"{FULL} {NEVER}"
    )
    # A face is what its owner's scenes are drawn from, and the look on it goes into every
    # one of them: it is asked for at rest.
    assert AT_REST == "The face is calm and at rest, mouth closed, looking levelly out."
    assert "of an adult" in PORTRAIT and "from the chest up" in PORTRAIT
    # A face is shown in an arch, rounded where the head is: the head is asked for small,
    # with room above it. Asked for close, every one lost its crown to the arch.
    assert "the head takes up about a third of the picture's height" in PORTRAIT
    assert "plain background above the hair" in PORTRAIT and "filling" not in PORTRAIT
    assert "Nothing below the chest" in FRAMED and "Plain background" in FRAMED


def test_a_face_painted_in_full_colour_keeps_the_colour_of_skin() -> None:
    """ "A limited palette" of gold and turquoise, taken at its word, painted a woman's
    face turquoise. A style that paints is told that skin is skin. Since 24 December 2026
    every one of the five paints in full colour, so every face is told so."""
    for house in HOUSE:
        style = styled(house, "bleached gold and turquoise, hard bright sunlight")
        for hero in (True, False):
            asked = portrait_prompt(style, "a broad woman of thirty with a shaved head", hero=hero)
            assert SKIN in asked, (house, hero)
        assert painted(style), house
    assert tuple(HOUSE) == PAINTED and SKIN == "Natural skin tones."
    # A story with no house style keeps its own words, and nothing is added to them.
    assert not painted("storybook gouache, alpine blues")
    # Someone a hero meets is not said to be an adult: their look says how old they are.
    met = portrait_prompt(styled("ink", "candle amber"), "a wiry boy of twelve", hero=False)
    assert f"{CLOSE}: a wiry boy of twelve." in met and "of an adult" not in met
