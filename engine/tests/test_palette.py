"""A story's own colours.

By itself the app is quiet. Inside a story it wears that story's colours, and whatever
set it wears, its words can be read: every set is held to the same contrast before it is
used, and a set that fails is left for the quiet look.
"""

from __future__ import annotations

import json
import random
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from paracosm.api.front import look_of, summary
from paracosm.game.demo import DEMO_LOOK, demo_spine, demo_world
from paracosm.game.models import load_state
from paracosm.game.planner import PlanInvalid, opening_schema, world_from_opening
from paracosm.game.worlds import (
    WorldLibrary,
    brief_digest,
    new_campaign_state,
    world_from_toml,
)
from paracosm.llm.base import LLMRequest
from paracosm.llm.fakes import fake_opening
from paracosm.media import palette
from paracosm.media.palette import (
    GROUNDS,
    LIGHTS,
    PAIRS,
    QUIET,
    READABLE,
    ROLES,
    build,
    checked,
    contrast,
    is_light,
    named,
    unreadable,
)
from paracosm.paths import PROMPTS_DIR, WORLDS_DIR

REPO = Path(__file__).resolve().parents[2]
THEME = REPO / "app" / "src" / "constants" / "theme.ts"
SAVES = Path(__file__).parent / "fixtures" / "saves"

BELL = {
    "ground": "#0F1B2B", "surface": "#182842", "line": "#2A3F60", "text": "#EAF0F6",
    "muted": "#9FB0C4", "accent": "#F2C879", "on_accent": "#1A1508",
}  # fmt: skip


def lowest(look: dict[str, str]) -> float:
    return min(contrast(look[words], look[under]) for words, under in PAIRS)


# -- the sum itself ----------------------------------------------------------------------------


def test_contrast_is_the_guidelines_own_sum() -> None:
    assert contrast("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert contrast("#FFFFFF", "#000000") == pytest.approx(21.0)  # either way round
    assert contrast("#12141B", "#12141B") == pytest.approx(1.0)
    # The grey that is exactly readable on white by the guidelines' own table.
    assert contrast("#767676", "#FFFFFF") == pytest.approx(4.54, abs=0.01)
    assert READABLE == 4.5


def test_the_quiet_look_is_the_apps_own_and_can_be_read() -> None:
    assert unreadable(QUIET) == [] and checked(QUIET) == QUIET and not is_light(QUIET)
    theme = THEME.read_text(encoding="utf-8")
    quiet = theme[theme.index("export const Colors") : theme.index("} as const")]
    names = {"ground": "background", "on_accent": "onAccent"}
    for role in ROLES:
        (colour,) = re.findall(rf"\b{names.get(role, role)}: '(#[0-9A-Fa-f]{{6}})'", quiet)
        assert colour.upper() == QUIET[role], role


# -- a set that cannot be read is not used --------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"muted": "#44506A"}, "muted on ground"),  # small words too dim to read
        ({"accent": "#3A4A6A"}, "accent on ground"),  # the goal is set in the accent
        ({"on_accent": "#F8E7C0"}, "on_accent on accent"),  # a button nobody could read
        ({"text": "#5F7088"}, "text on surface"),
    ],
)
def test_a_set_whose_words_could_not_be_read_is_left_for_the_quiet_look(
    change: dict[str, str], why: str
) -> None:
    look = {**BELL, **change}
    assert why in unreadable(look)
    assert checked(look) == {}  # nothing is put right: nearly readable is not readable


@pytest.mark.parametrize(
    "broken",
    [
        {**BELL, "accent": "gold"},
        {**BELL, "accent": "#F2C87"},
        {**BELL, "accent": "#F2C8791"},
        {**BELL, "accent": 15911033},
        {role: colour for role, colour in BELL.items() if role != "line"},
        "snow blue",
        None,
        [],
    ],
)
def test_anything_that_is_not_seven_colours_is_no_set_at_all(broken: Any) -> None:
    assert checked(broken) == {}


def test_a_set_is_kept_as_written_apart_from_its_case() -> None:
    assert checked({role: colour.lower() for role, colour in BELL.items()}) == BELL
    assert checked({**BELL, "second": "#F070C8"}) == BELL  # a colour with no work is dropped


# -- the eight stories that ship -----------------------------------------------------------------


def starters() -> list[Any]:
    library = WorldLibrary()
    assert library.load(WORLDS_DIR) == 8
    return list(library.all())


def test_every_starter_story_has_colours_of_its_own_that_can_be_read() -> None:
    worlds = starters()
    for world in worlds:
        assert list(world.look) == list(ROLES), world.id
        assert unreadable(world.look) == [] and lowest(world.look) >= 5.0, world.id
    # Its own: no two stories stand on the same ground or carry the same light.
    assert len({world.look["ground"] for world in worlds}) == 8
    assert len({world.look["accent"] for world in worlds}) == 8
    assert QUIET["ground"] not in {world.look["ground"] for world in worlds}
    # Two are sunlit stories, light where the others are dark: a desert at noon, and a
    # whitewashed terrace at evening.
    assert [world.id for world in worlds if is_light(world.look)] == [
        "heron-nights", "saffron-gate",
    ]  # fmt: skip


def test_three_of_them_are_as_they_were_drawn_on_the_board() -> None:
    drawn = {
        "glass-ledger": ("#130F1D", "#58E0D0"),
        "saffron-gate": ("#F6EBD3", "#0B6E78"),
        "silent-bell": ("#0F1B2B", "#F2C879"),
    }
    by_id = {world.id: world for world in starters()}
    for world_id, (ground, accent) in drawn.items():
        assert (by_id[world_id].look["ground"], by_id[world_id].look["accent"]) == (ground, accent)


def silent_bell(look: str) -> dict[str, Any]:
    source = (WORLDS_DIR / "silent-bell" / "world.toml").read_text(encoding="utf-8")
    start = source.index("[look]")
    end = source.index("[clock]")
    return tomllib.loads(source[:start] + look + "\n" + source[end:])


def test_a_world_file_with_colours_that_cannot_be_read_still_loads_and_wears_the_quiet_look() -> (
    None
):
    dim = "[look]\n" + "".join(
        f'{role} = "{colour}"\n' for role, colour in {**BELL, "muted": "#44506A"}.items()
    )
    assert world_from_toml(silent_bell(dim)).look == {}
    assert world_from_toml(silent_bell("")).look == {}  # a file that names none
    assert world_from_toml(silent_bell('[look]\nground = "#000000"\n')).look == {}  # half a set


def test_what_colours_a_story_wears_is_no_part_of_its_fingerprint() -> None:
    for world in starters():
        before = brief_digest(world)
        world.look = {}
        assert brief_digest(world) == before, world.id


# -- a story a player describes --------------------------------------------------------------------


def test_every_pair_of_words_a_writer_may_choose_builds_a_set_that_can_be_read() -> None:
    assert len(GROUNDS) * len(LIGHTS) == 72
    for ground in GROUNDS:
        for light in LIGHTS:
            look = named(ground, light)
            assert list(look) == list(ROLES), (ground, light)
            assert unreadable(look) == [], (ground, light)
            assert is_light(look) == GROUNDS[ground][1], (ground, light)
    # A different ground is a different page, and a different light a different accent.
    assert len({named(ground, "gold")["ground"] for ground in GROUNDS}) == len(GROUNDS)
    assert len({named("ink", light)["accent"] for light in LIGHTS}) == len(LIGHTS)


def test_a_thousand_sets_built_from_any_two_hues_can_all_be_read() -> None:
    dice = random.Random(20261215)
    for _ in range(1000):
        look = build(dice.uniform(0, 360), dice.uniform(0, 360), dice.random() < 0.3)
        assert look and lowest(look) >= READABLE


def test_a_colour_that_starts_too_close_to_its_ground_is_moved_until_it_can_be_read() -> None:
    ground, surface = "#0F1321", "#171C2F"
    dim = palette._hex(4, 0.30, 0.80)  # a red too dark to read on a night page
    assert contrast(dim, ground) < READABLE
    moved = palette._until_readable(4, 0.30, 0.80, (ground, surface), 0.02)
    assert contrast(moved, ground) >= READABLE and contrast(moved, surface) >= READABLE
    # And on a light page it is moved the other way, darker.
    pale = palette._until_readable(40, 0.70, 0.80, ("#F2EAD9",), -0.02)
    assert contrast(pale, "#F2EAD9") >= READABLE
    assert palette.luminance(pale) < palette.luminance(palette._hex(40, 0.70, 0.80))


def test_a_word_off_its_list_is_read_as_the_plain_one_and_two_are_the_quiet_look() -> None:
    assert named("the moon", "the sun") == {} == named(None, None) == named(7, [])
    assert named("sea", "puce") == named("sea", palette.DEFAULT_LIGHT)
    assert named("nowhere", "teal") == named(palette.DEFAULT_GROUND, "teal")
    assert palette.settle({"ground": "sea", "light": "puce"}) == {"ground": "sea", "light": "gold"}
    assert palette.settle("blue") == palette.settle(None) == {"ground": "ink", "light": "gold"}


def opening(prompt: str = "a lighthouse keeper who hears the sea talking") -> dict[str, Any]:
    request = LLMRequest(role="planner", system=(), user="", meta={"context": {
        "prompt": prompt, "rating": "PG-13",
    }})  # fmt: skip
    return fake_opening(request)


def test_an_openings_writer_is_asked_for_two_words_and_the_story_wears_what_they_build() -> None:
    colours = opening_schema(0)["properties"]["colours"]
    assert colours["properties"]["ground"]["enum"] == list(GROUNDS)
    assert colours["properties"]["light"]["enum"] == list(LIGHTS)
    assert "colours" in opening_schema(0)["required"]
    world, _ = world_from_opening(opening(), rating="PG-13", world_id="w_test")
    assert world.look == named("ink", "amber") != {}
    state = new_campaign_state(world, demo_spine(), player_id="pl_test")
    assert state.look == world.look and state.look is not world.look  # the story's own copy


@pytest.mark.parametrize("said", [{"ground": "the moon", "light": "the sun"}, "blue", None, {}])
def test_colours_off_their_lists_never_send_an_opening_back(said: Any) -> None:
    data = opening()
    data["colours"] = said
    world, _ = world_from_opening(data, rating="PG-13", world_id="w_test")  # no PlanInvalid
    assert world.look == {}
    data = opening()
    del data["colours"]  # a writer that leaves them out altogether
    assert world_from_opening(data, rating="PG-13", world_id="w_test")[0].look == {}
    data = opening()
    data["title"] = ""  # what an opening is still sent back for
    with pytest.raises(PlanInvalid):
        world_from_opening(data, rating="PG-13", world_id="w_test")


def test_the_writer_is_told_the_same_words_the_code_knows() -> None:
    told = (PROMPTS_DIR / "opening.md").read_text(encoding="utf-8")
    (line,) = [row for row in told.split("\n") if row.startswith('- "colours" are')]
    grounds = line[line.index('"ground" is') : line.index('"light" is')]
    lights = line[line.index('"light" is') : line.index("Choose both")]
    assert re.findall(r"(?:colour: |\), )([a-z]+) \(", grounds) == list(GROUNDS)
    assert re.findall(r"[a-z]+", lights.split(":", 1)[1]) == list(LIGHTS)


# -- what the app is sent -------------------------------------------------------------------------


def test_the_app_is_sent_a_storys_colours_and_whether_its_page_is_light() -> None:
    world = demo_world()
    assert unreadable(world.look) == [] and world.look == DEMO_LOOK  # the demonstration story's own
    world.look = {}
    plain = new_campaign_state(world, demo_spine(), player_id="pl_test")
    assert look_of(plain) is None and summary(plain)["look"] is None and look_of(None) is None

    world.look = dict(BELL)
    state = new_campaign_state(world, demo_spine(), player_id="pl_test")
    assert look_of(state) == {**BELL, "light": False} == summary(state)["look"]
    json.dumps(look_of(state))  # it is plain data

    state.look = {**BELL, "muted": "#44506A"}  # a set kept from before a rule changed
    assert look_of(state) is None  # is held to the rule as it is sent


@pytest.mark.parametrize("name", ["6b88967-solo", "0021f40-solo", "65dfc33-solo"])
def test_a_story_begun_before_stories_had_colours_wears_the_quiet_look(name: str) -> None:
    saved = json.loads((SAVES / f"{name}.json").read_text(encoding="utf-8"))
    state = load_state(saved["state"])
    assert state.look == {} and look_of(state) is None
