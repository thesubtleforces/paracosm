"""The game's words: who speaks where, what is promised, and what is never said.

The owner chose these on a board of drawn options (docs/design/BRAND.md). They are held
here so that a later line, written in a hurry, cannot quietly change the voice.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from helpers import FixedDice, make_bench
from paracosm.app import Services
from paracosm.core.actions import WALK_EMOJI
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.mechanics import Check, Resolution
from paracosm.game.narrator import SAYING_BEGINS, narrator_request, note_saying, party_request
from paracosm.game.worlds import (
    MAX_HOOK,
    WorldLibrary,
    brief_digest,
    new_campaign_state,
    world_from_toml,
)
from paracosm.llm.base import FakeLLM, LLMRequest
from paracosm.llm.fakes import fake_narrator, fake_planner, fake_referee
from paracosm.paths import PROMPTS_DIR, WORLDS_DIR
from paracosm.strings import Catalogue
from test_party import GROUP, begin, press, seat_users, table_library

REPO = Path(__file__).resolve().parents[2]
BRAND = REPO / "docs" / "design" / "BRAND.md"
ALICE, BOB = 111, 222

# Words the Game Master never uses, and where one of them is something else: the name of
# a length of story, and a word of the terms.
NEVER = ("AI-powered", "immersive", "unleash", "limitless", "infinite", "endless", "journey",
         "experience", "content", "users", "epic", "ultimate")  # fmt: skip
SOMETHING_ELSE = {
    ("epic", "length.epic"),
    ("epic", "length.label.epic"),
    ("content", "legal.terms"),
}
# Doors that are doors, in the game's two old jokes.
REAL_DOORS = {"fourthwall.flavor", "xyzzy.lines"}
# Spoken of, and not speaking: a wait is a stage direction.
THIRD_PERSON = {"system.working"}


def every_line() -> list[tuple[str, str]]:
    """Every line a player can be shown, each phrasing of it, as it is written."""
    with open(Catalogue().path, "rb") as fh:
        raw = tomllib.load(fh)
    lines: list[tuple[str, str]] = []

    def walk(prefix: str, node: dict[str, Any]) -> None:
        for name, value in node.items():
            key = f"{prefix}.{name}" if prefix else name
            if isinstance(value, dict):
                walk(key, value)
            else:
                texts = value if isinstance(value, list) else [value]
                lines.extend((key, str(text)) for text in texts)

    walk("", raw)
    return lines


def starter_worlds() -> list[Any]:
    worlds = []
    for path in sorted(WORLDS_DIR.glob("*/world.toml")):
        with open(path, "rb") as fh:
            worlds.append(world_from_toml(tomllib.load(fh)))
    return worlds


# -- what is never said --------------------------------------------------------------------------


def test_no_line_uses_a_word_the_game_master_never_uses() -> None:
    found = [
        (word, key)
        for key, text in every_line()
        for word in NEVER
        if re.search(rf"\b{re.escape(word)}\b", text, re.IGNORECASE)
    ]
    assert set(found) == SOMETHING_ELSE


def test_a_story_is_never_a_door_and_nothing_to_step_into_is_signed_with_one() -> None:
    """Another game in the same shop leads with "Pick a door. Step inside." The mark here
    is an arch of light, and stays. In words a story is a story, and what opens a scene to
    step into carries a sign of its own."""
    doors = {key for key, text in every_line() if "door" in text.lower() or "🚪" in text}
    assert doors == REAL_DOORS
    assert WALK_EMOJI != "🚪"
    for path in (REPO / "engine" / "src" / "paracosm").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"🚪", source):
            line = source[: match.end()].count("\n") + 1
            near = source.splitlines()[line - 1]
            assert "Go through the open door" in near, f"{path.name}:{line} {near.strip()}"
    walk = [text for key, text in every_line() if key.startswith("walk.")]
    assert walk and not any("door" in text.lower() for text in walk)


def test_outside_a_story_the_game_master_speaks_and_is_not_spoken_of() -> None:
    spoken_of = {key for key, text in every_line() if text.startswith("The Game Master ")}
    assert spoken_of == THIRD_PERSON
    strings = Catalogue()
    for key in ("system.maintenance", "system.try_again", "system.refused", "lobby.none_ready",
                "table.round_refused", "rolls.title", "hint.dice"):  # fmt: skip
        assert re.search(r"\bI\b", strings.t(key)), key


# -- what is always said -------------------------------------------------------------------------


def test_it_says_it_is_an_ai_in_its_first_breath_wherever_it_introduces_itself() -> None:
    strings = Catalogue()
    for key in ("lobby.welcome", "table.welcome", "table.hello"):
        first = strings.t(key).split(".")[0:2]
        assert "an AI" in ". ".join(first), key
    assert strings.t("about.plain") == "An AI writes the story. This game is for adults."
    assert "a Game Master that is an AI" in strings.t("about.game")


def test_the_promise_is_the_one_that_was_chosen_and_the_shelf_keeps_it() -> None:
    strings = Catalogue()
    assert strings.t("about.promise") == "Many endings. Find yours."
    assert strings.t("about.word") == "n. a richly detailed imaginary world."
    behind = "What you choose, and how your luck runs, decides which"
    assert strings.t("about.promise_more").startswith(behind)
    for key in ("lobby.shelf", "lobby.shelf_one"):
        assert "more than one ending" in strings.t(key, count="Six") and behind in strings.t(
            key, count="Six"
        )
    # Money, limits and the law are said plainly: the age line names no host.
    adults = strings.t("lobby.adults")
    assert "18 or older" in adults and "/terms" in adults and not re.search(r"\bI\b", adults)


def test_every_line_the_brand_notes_say_is_in_the_game_is_in_the_game() -> None:
    notes = BRAND.read_text(encoding="utf-8")
    start = notes.index("**Lines to steer by**")
    listed = notes[start : notes.index("**Words it never uses:**")]
    lines = re.findall(r'^- "(.+)"$', listed, flags=re.MULTILINE)
    assert len(lines) >= 5
    said = " ".join(text for _, text in every_line())
    for line in lines:
        assert line in said, line
    never = notes[notes.index("**Words it never uses:**") : notes.index("**Words it uses:**")]
    for word in NEVER:
        assert word.lower() in never.lower(), word


def test_what_is_in_the_dark_is_the_games_own() -> None:
    """The classic edition's Game Master kept another game's creature in the dark, and it
    turned up in a real scene. The game's own is made of its promise: an ending is
    something a hero finds, and in the dark a loose one may find the hero first (the
    owner's choice, 26 December 2026)."""
    told = (PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8")
    assert (
        "in a dark place where the hero has no light, the narration may remark, once and in "
        'passing, that "there are loose endings about".'
    ) in told
    # A figure of speech, and the scene is otherwise as it would have been: the fifth
    # wording tried on the real narrators (docs/design/BRAND.md). Told the reason for the
    # line, the premium one said the reason in a scene.
    for held in (
        "It is a figure of speech",
        'the scene still closes on its decision, and "choices" is filled as always',
        "Do not explain it.",
    ):
        assert held in told, held
    assert "an ending is something the hero finds" not in told and "earns one dry" not in told
    theirs = "There are loose endings about, and one of them looks satisfied."
    assert sum(theirs in text for key, text in every_line() if key == "fourthwall.flavor") == 1
    # Nothing the game says, or is told to say, names the other game's creature.
    written = [text for _, text in every_line()]
    written += [path.read_text(encoding="utf-8") for path in sorted(PROMPTS_DIR.glob("*.md"))]
    assert sum("loose endings" in text for text in written) == 2  # and both were searched
    assert not any(re.search(r"\bgrues?\b", text, re.IGNORECASE) for text in written)
    notes = BRAND.read_text(encoding="utf-8")
    assert "**What is in the dark.**" in notes and "in place of the grue" in notes


def test_the_remark_about_the_dark_is_made_once_in_a_story(services: Services) -> None:
    """Left to the narrator, the everyday one made it in a third of its dark scenes and the
    premium one in eight of ten. A little tradition is said once: a story notes that it
    has been, and its narrator is not told of the saying again. (Told instead not to
    repeat it, the everyday narrator returned a scene with no choices 22 times in 60,
    against 8 in 60 on the old instructions at the same moment.)"""
    spine = demo_spine()
    state = new_campaign_state(demo_world(), spine, player_id="pl_test")
    hero = state.seats[0]
    res = Resolution(check=Check(seat="a", intent="Go down into the cellar"))

    def told(table: bool = False) -> tuple[str, str]:
        if table:
            request = party_request(
                state, spine, [(hero, res)], [], budget="pilot", timeout_s=10, meta={}
            )
        else:
            request = narrator_request(
                state, spine, hero, res, [], budget="pilot", timeout_s=10, meta={}
            )
        return request.system[0].text, request.user

    whole = (PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8")
    assert whole.count(SAYING_BEGINS) == 1
    note_saying(state, "The stair goes down into the dark, and you have no lamp.")
    before = told()
    assert before[0] == whole and told(table=True)[0] == whole
    note_saying(state, "It is dark down here. Loose Endings about, then.")
    for doctrine, asked in (told(), told(table=True)):
        # The rest of its instructions are as they were, to the letter.
        assert "loose endings" not in doctrine and "this game's own" not in doctrine
        assert "- Old text-adventure wit is seasoning, never pastiche.\n" in doctrine
        assert len(doctrine.splitlines()) == len(whole.splitlines())
        assert "loose endings" not in asked.lower()
    assert told()[1] == before[1]  # and nothing is added to what it is asked

    # In play: the scene that says it is the last that may, alone and at a table.
    def narrator(request: LLMRequest) -> dict[str, Any]:
        scene = fake_narrator(request)
        scene["narration"] = "There are loose endings about. " + scene["narration"]
        return scene

    model = FakeLLM({"referee": fake_referee, "narrator": narrator, "planner": fake_planner})
    bench = make_bench(
        services, allow=[ALICE, GROUP], confirmed=[ALICE], worlds=table_library(),
        dice=FixedDice([13] * 12), models={"fake": model},
    )  # fmt: skip
    seat_users(bench)
    bench.say(ALICE, ALICE, "/start")
    bench.tap_label(ALICE, ALICE, "The Drowned Light")
    bench.answer_who(ALICE, ALICE)
    assert not bench.state(ALICE).notes.get("said_loose_endings")
    bench.tap(ALICE, ALICE, 0)
    assert bench.state(ALICE).notes["said_loose_endings"] == 1
    bench.tap(ALICE, ALICE, 0)
    first, second = [call.system[0].text for call in model.calls if call.role == "narrator"][:2]
    assert "loose endings" in first and "loose endings" not in second
    begin(bench, BOB)
    press(bench, ALICE, "Climb to the lamp room")
    press(bench, BOB, "Search the keeper's quarters")
    assert bench.state(GROUP).turn == 1 and bench.state(GROUP).notes["said_loose_endings"] == 1


def test_the_apps_own_copy_of_the_front_page_is_the_catalogues_word_for_word() -> None:
    """The app shows the game's words as the game sends them. Its own copy stands in only
    while the game cannot be reached, and must not say something else."""
    source = (REPO / "app" / "src" / "lib" / "words.ts").read_text(encoding="utf-8")
    body = source[source.index("export const FRONT") :]
    strings = Catalogue()
    wanted = {
        "opening": strings.t("lobby.opening"),
        "welcome": strings.t("lobby.welcome"),
        "word": strings.t("about.word"),
        "promise": strings.t("about.promise"),
        "promise_more": strings.t("about.promise_more"),
        "plain": strings.t("about.plain"),
    }
    for key, text in wanted.items():
        found = re.search(rf"\b{key}:\s*(?:'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\")", body)
        assert found, key
        assert (found.group(1) or found.group(2)) == text, key


# -- two lines that have already begun a story ---------------------------------------------------


def test_each_starter_story_has_two_lines_of_its_own_and_its_plan_does_not_depend_on_them() -> None:
    worlds = starter_worlds()
    assert len(worlds) == 8
    hooks = [world.hook for world in worlds]
    assert len(set(hooks)) == 8
    own = Catalogue().t("lobby.opening")
    for world in worlds:
        hook = world.hook
        assert hook and len(hook) <= MAX_HOOK and not hook.endswith("…"), world.id
        # Two lines, as the game's own is.
        assert len(re.findall(r"[.!?](?:\s|$)", hook)) == 2, world.id
        assert hook != own
        # It tells only what the first scene shows: nobody in it is named before they are met.
        for hero in world.cast:
            assert hero.name.split()[0] not in hook, world.id
        # A plan written before the story had its lines is still that story's plan.
        before = brief_digest(world)
        world.hook = ""
        assert brief_digest(world) == before


def test_a_card_someone_passed_on_opens_with_that_storys_own_lines(services: Services) -> None:
    world = demo_world()
    world.hook = "The lamp went out at nine. The ship is due at ten."
    library = WorldLibrary()
    library.add(world, demo_spine())
    bench = make_bench(services, allow=[ALICE], worlds=library)
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, f"/start {world.id}")
    card = bench.last(ALICE).text
    # The Game Master says who is speaking first. Then which story this is, and under its
    # name that story's own two lines: they are with their story, and so make sense.
    who = card.index("Welcome in. I'm the Game Master: an AI")
    which = card.index("Your story is ready: The Drowned Light.")
    lines = card.index("“The lamp went out at nine. The ship is due at ten.”")
    assert who == 0 and who < which < lines < card.index("Stories can turn dark.")
    assert card[which:].split("\n")[1].startswith("“The lamp went out at nine.")
    assert "The ferryman" not in card and "<i>" not in card


# -- under an ending -----------------------------------------------------------------------------


def play_to_the_end(bench: Any, user: int = ALICE) -> str:
    bench.say(user, user, "/start")
    bench.tap(user, user, 0)  # the first story on the shelf
    for _ in range(40):
        if bench.state_or_none(user) is None:
            break
        bench.tap(user, user, 0)
    ending = str(bench.scenes(user)[-1].text)
    assert "<b>" in ending, "the story did not end"
    return ending


def test_an_ending_says_how_many_of_the_storys_endings_are_now_found(services: Services) -> None:
    """The promise is endings to find. So the moment a story ends is where the game says
    how many it has, and how many of them this player has reached."""
    bench = make_bench(services, allow=[ALICE], dice=FixedDice([15] * 200))
    bench.tg.add_user(ALICE, "Alice")
    total = len(demo_spine().endings)
    assert total >= 2
    words = {2: "two", 3: "three", 4: "four"}[total]
    first = play_to_the_end(bench)
    assert f"<i>Well played. That is one of this story's {words} endings.</i>" in first
    player = services.identities.find_player("telegram", ALICE)
    assert player is not None
    # The same ending reached again is still one found.
    again = play_to_the_end(bench)
    assert f"That is one of this story's {words} endings." in again
    # Every other ending found before, this one is the last of them.
    known = [e.id for e in demo_spine().endings]
    state = bench.state(ALICE)
    for ending_id in known:
        if ending_id != state.ending_id:
            services.passport.stamp(
                player.id, world_id=state.world_id, title=state.title, ending_id=ending_id,
                endings_total=total,
            )  # fmt: skip
    line = bench.engine.ending_aside(player.id, state, demo_spine())
    assert line == f"Well played. You have now found all {words} of its endings."
    if total > 2:
        services.passport.forget_player(player.id)
        services.passport.stamp(
            player.id, world_id=state.world_id, title=state.title,
            ending_id=next(i for i in known if i != state.ending_id), endings_total=total,
        )  # fmt: skip
        line = bench.engine.ending_aside(player.id, state, demo_spine())
        assert line == f"Well played. That makes two of its {words} endings."


def test_the_count_under_an_ending_is_of_the_endings_the_story_has_today(
    services: Services,
) -> None:
    """The same count as numbers, which the app draws as a row of small arches."""
    bench = make_bench(services, allow=[ALICE], dice=FixedDice([15] * 200))
    bench.tg.add_user(ALICE, "Alice")
    play_to_the_end(bench)
    player = services.identities.find_player("telegram", ALICE)
    assert player is not None
    state, spine = bench.state(ALICE), demo_spine()
    total = len(spine.endings)
    counted = bench.engine.endings_found
    assert counted(player.id, state, spine) == (1, total)

    def stamp(ending_id: str) -> None:
        services.passport.stamp(
            player.id, world_id=state.world_id, title=state.title, ending_id=ending_id,
            endings_total=total,
        )  # fmt: skip

    # An ending found under an earlier plan of this story stays in the passport. It is not
    # one of the endings there are to find today, and is not counted toward them.
    stamp("an_ending_of_last_year")
    assert counted(player.id, state, spine) == (1, total)
    # Another story's ending is nothing to this one.
    services.passport.stamp(
        player.id, world_id="another-story", title="Another", endings_total=3,
        ending_id=next(e.id for e in spine.endings if e.id != state.ending_id),
    )  # fmt: skip
    assert counted(player.id, state, spine) == (1, total)
    # Every one of them found, some of them twice: all, and never more than there are.
    for ending in spine.endings:
        stamp(ending.id)
        stamp(ending.id)
    assert counted(player.id, state, spine) == (total, total)
    odd = replace(state, ending_id="an_ending_this_plan_does_not_name")
    assert counted(player.id, odd, spine) == (total, total)
    # A story with one ending has nothing to count toward. Nor has one that is not on the
    # shelf, nor one whose plan cannot be read.
    one = demo_spine()
    one.endings = one.endings[-1:]
    assert counted(player.id, state, one) is None
    assert counted(player.id, replace(state, world_id="a-story-of-their-own"), spine) is None
    assert counted(player.id, state, None) is None


def test_a_story_with_the_one_ending_claims_none_to_find(services: Services) -> None:
    spine = demo_spine()
    spine.endings = spine.endings[-1:]
    library = WorldLibrary()
    library.add(demo_world(), spine)
    bench = make_bench(services, allow=[ALICE], worlds=library, dice=FixedDice([15] * 200))
    bench.tg.add_user(ALICE, "Alice")
    bench.say(ALICE, ALICE, "/start")
    shelf = bench.last(ALICE).text
    assert "One story is ready. Begin it below" in shelf and "more than one ending" not in shelf
    ended = play_to_the_end(bench)
    assert "<i>Well played. Another?</i>" in ended and "endings" not in ended


@pytest.mark.parametrize("where", ["lobby", "table"])
def test_each_greeting_has_its_three_forms(where: str) -> None:
    strings = Catalogue()
    new = strings.t(f"{where}.welcome")
    back, staying = strings.t(f"{where}.welcome_back"), strings.t(f"{where}.another")
    assert "an AI" in new and "the dice have their say" in new
    assert back.endswith("I kept a light on.") and "an AI" not in back
    assert staying == "Another, then."


def test_what_telegram_shows_of_the_bot_fits_and_is_what_the_runbook_says_to_paste() -> None:
    """Before anyone presses Start, Telegram shows a bot's description, and its profile
    shows a line. Both are pasted by hand into @BotFather, from the runbook."""
    strings = Catalogue()
    description, short = strings.t("about.bot_description"), strings.t("about.bot_short")
    assert len(description) <= 512 and len(short) <= 120  # Telegram's limits
    assert description.startswith(strings.t("lobby.opening"))
    assert "an AI" in description and "For adults." in description and "For adults." in short
    assert short.startswith(strings.t("about.promise"))
    runbook = (REPO / "docs" / "launch" / "RUNBOOK.md").read_text(encoding="utf-8")
    pasted = "\n".join(line[2:] if line.startswith("  ") else line for line in runbook.splitlines())
    assert description in pasted and short in pasted
