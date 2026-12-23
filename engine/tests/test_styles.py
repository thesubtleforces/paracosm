"""The house styles: five hand-made ways to draw, and every story's pictures are one of them.

The owner chose them on a board of five samples of one scene (docs/design/BRAND.md). What
is held here: that every picture of a story is asked for in that story's one style, word
for word; that each story on the shelf names one; and that a story a player describes is
given one by its opening's writer and is never sent back over it.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.planner import PlanInvalid, opening_schema, world_from_opening
from paracosm.game.worlds import (
    WorldError,
    WorldLibrary,
    brief_digest,
    new_campaign_state,
    world_from_toml,
)
from paracosm.llm.base import LLMRequest
from paracosm.llm.fakes import fake_opening
from paracosm.media.prompts import NEVER, picture_prompt, portrait_prompt
from paracosm.media.styles import DEFAULT, HOUSE, NAMES, settle, styled
from paracosm.paths import PROMPTS_DIR, WORLDS_DIR

REPO = Path(__file__).resolve().parents[2]

# Words that say how a picture is made. A story's own "style" line says only its colours
# and light: the house style says the rest, and two media asked for at once is a muddle.
MEDIA = ("gouache", "linocut", "watercolour", "risograph", "pulp", "illustration",
         "painterly", "painting", "cinematic", "cross-hatching", "ink wash", "oils")  # fmt: skip


def test_there_are_five_and_each_has_a_name_a_person_reads() -> None:
    assert list(HOUSE) == ["gouache", "linocut", "ink", "print", "pulp"]
    assert list(NAMES) == list(HOUSE) and DEFAULT in HOUSE
    for name, sentence in HOUSE.items():
        # One sentence with no full stop inside it: it is given as the first sentence of
        # a prompt, and the story's own colours as the second.
        assert sentence and "." not in sentence and sentence[0].isupper(), name
    assert len(set(HOUSE.values())) == 5


@pytest.mark.parametrize("house", list(HOUSE))
def test_a_house_style_leads_every_prompt_word_for_word(house: str) -> None:
    style = styled(house, "storm blues and lamplight gold")
    assert style == f"{HOUSE[house]}. Storm blues and lamplight gold"
    scene = picture_prompt(style, "A lit doorway in a lighthouse at dusk.")
    assert scene.startswith(f"{HOUSE[house]}. Storm blues and lamplight gold. A lit doorway")
    assert scene.endswith(f"{NEVER} Nothing gory, nothing explicit.")
    face = portrait_prompt(style, "a slight young woman in a wool coat")
    assert face.startswith(f"{HOUSE[house]}. Storm blues and lamplight gold. A bust portrait")


def test_each_sentence_is_the_one_written_down_word_for_word() -> None:
    """Change a word of a style's sentence and every picture of every story drawn in it
    changes. So the five are written down where the maker reads them, and held to that."""
    written = (REPO / "docs" / "design" / "MEDIA.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `([a-z]+)` \| ([^|]+?) \|$", written, flags=re.MULTILINE))
    assert rows == HOUSE


def test_a_picture_is_never_signed() -> None:
    """A drawing or a print made by hand is as often signed in a corner, and a model asked
    for one signed it: seen once, on an ink drawing, the first time the styles were drawn."""
    assert "no signature" in NEVER and "no lettering" in NEVER and "no watermark" in NEVER


def test_a_storys_own_words_are_tidied_and_one_with_no_house_style_keeps_them_as_they_are() -> None:
    assert styled("ink", "  candle amber,\n deep violet shadow. ") == (
        f"{HOUSE['ink']}. Candle amber, deep violet shadow"
    )
    assert styled("pulp", "") == HOUSE["pulp"]  # no colours of its own: the house style alone
    # A story begun before there were house styles, and a word that is not one of them.
    assert styled("", "moody ink and watercolour, storm blues") == (
        "moody ink and watercolour, storm blues"
    )
    assert styled("oil on velvet", "storm blues") == "storm blues"


@pytest.mark.parametrize("said", [None, "", 7, "Gouache", "oil on velvet", ["ink"], {"a": 1}])
def test_a_word_that_is_not_one_of_the_five_is_read_as_the_plain_one(said: Any) -> None:
    assert settle(said) == DEFAULT
    assert [settle(name) for name in HOUSE] == list(HOUSE)


# -- the eight stories that ship -----------------------------------------------------------------


def starters() -> list[Any]:
    library = WorldLibrary()
    assert library.load(WORLDS_DIR) == 8
    return list(library.all())


def test_every_starter_story_is_drawn_in_one_house_style_and_between_them_all_five() -> None:
    worlds = starters()
    for world in worlds:
        assert world.house in HOUSE, world.id
        own = tomllib.loads((WORLDS_DIR / world.id / "world.toml").read_text(encoding="utf-8"))
        # What the picture model is given: the house style, then the file's own words.
        assert world.style == styled(world.house, own["style"]), world.id
        assert world.style.startswith(HOUSE[world.house] + ". "), world.id
        # The file says colours and light, and leaves the medium to the house style.
        assert not [word for word in MEDIA if word in own["style"].lower()], world.id
        # Its opening picture, when it is drawn again, is asked for in that style.
        asked = picture_prompt(world.style, world.opening.picture)
        assert asked.startswith(HOUSE[world.house] + ". "), world.id
        # And so is every picture of a story begun from it.
        spine = demo_spine()
        assert new_campaign_state(world, spine, player_id="pl_test").style == world.style
    assert {world.house for world in worlds} == set(HOUSE)
    by_id = {world.id: world.house for world in worlds}
    # The three the owner had redrawn on the board, in the styles they were redrawn in.
    assert (by_id["glass-ledger"], by_id["karrow-ford"], by_id["six-lights-below"]) == (
        "print", "linocut", "pulp",
    )  # fmt: skip


def silent_bell(house: str | None) -> dict[str, Any]:
    raw = tomllib.loads((WORLDS_DIR / "silent-bell" / "world.toml").read_text(encoding="utf-8"))
    if house is None:
        del raw["house"]
    else:
        raw["house"] = house
    return raw


def test_a_world_file_names_a_house_style_or_none_and_never_one_that_is_not() -> None:
    assert world_from_toml(silent_bell("linocut")).style.startswith(HOUSE["linocut"] + ". Alpine")
    # A file that names none is drawn in its own words, as every story once was.
    plain = world_from_toml(silent_bell(None))
    assert (plain.house, plain.style) == ("", "alpine blues and lantern gold, soft snowlight")
    with pytest.raises(WorldError, match="is not a house style"):
        world_from_toml(silent_bell("oil on velvet"))


def test_how_a_story_is_drawn_is_no_part_of_its_fingerprint() -> None:
    """A plan is written from who is in a story and what happens. It is not told how the
    pictures are drawn, so a story redrawn in another style is still that plan's story."""
    for world in starters():
        before = brief_digest(world)
        world.house, world.style = "pulp", styled("pulp", "any colours at all")
        assert brief_digest(world) == before, world.id
        world.pitch += " And more."
        assert brief_digest(world) != before, world.id  # what a plan does depend on


def test_the_demonstration_story_is_drawn_in_a_house_style_too() -> None:
    world = demo_world()
    assert world.house == "ink" and world.style.startswith(HOUSE["ink"] + ". Storm blues")


# -- a story a player describes --------------------------------------------------------------------


def opening(prompt: str = "a lighthouse keeper who hears the sea talking") -> dict[str, Any]:
    request = LLMRequest(role="planner", system=(), user="", meta={"context": {
        "prompt": prompt, "rating": "PG-13",
    }})  # fmt: skip
    return fake_opening(request)


def test_an_openings_writer_chooses_one_of_the_five_and_says_only_colours_beside_it() -> None:
    schema = opening_schema(0)
    assert schema["properties"]["house"] == {"type": "string", "enum": list(HOUSE)}
    assert "house" in schema["required"] and "style" in schema["required"]
    data = opening()
    data["house"], data["style"] = "linocut", "torch orange and slate blue, river mist."
    world, _ = world_from_opening(data, rating="PG-13", world_id="w_test")
    assert world.house == "linocut"
    assert world.style == f"{HOUSE['linocut']}. Torch orange and slate blue, river mist"
    state = new_campaign_state(world, demo_spine(), player_id="pl_test")
    assert state.style == world.style


@pytest.mark.parametrize("said", ["oil on velvet", "", None, 3, ["ink"]])
def test_a_house_style_off_the_list_never_sends_an_opening_back(said: Any) -> None:
    data = opening()
    data["house"] = said
    world, _ = world_from_opening(data, rating="PG-13", world_id="w_test")  # no PlanInvalid
    assert world.house == DEFAULT and world.style.startswith(HOUSE[DEFAULT] + ". ")
    data = opening()
    del data["house"]  # a writer that leaves it out altogether
    assert world_from_opening(data, rating="PG-13", world_id="w_test")[0].house == DEFAULT
    data = opening()
    data["title"] = ""  # what an opening is still sent back for
    with pytest.raises(PlanInvalid):
        world_from_opening(data, rating="PG-13", world_id="w_test")


def test_the_writer_is_told_the_same_five_the_code_knows() -> None:
    told = (PROMPTS_DIR / "opening.md").read_text(encoding="utf-8")
    (line,) = [row for row in told.split("\n") if row.startswith('- "house" is')]
    ways = line[line.index("suits the story:") : line.index('"style" is then')]
    assert re.findall(r"(?:: |\), )([a-z]+) \(", ways) == list(HOUSE)
    # And is told to keep the medium out of "style", where it would argue with the house's.
    assert "Never name the medium there" in line
    # Nor anything that could be drawn: seen for real, on the first pictures drawn this
    # way, a story's "black water" was in every one of them, a face included.
    assert "name nothing there that could be drawn" in line
    assert "(palette and light)" in told and "medium, light" not in told
