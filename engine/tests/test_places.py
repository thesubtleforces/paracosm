"""Which of its plan's places a story is in, and which it has been to: what its map is lit by."""

from __future__ import annotations

import pytest

from paracosm.core.stories import merge_plan
from paracosm.game.demo import demo_spine, demo_world
from paracosm.game.narrator import campaign_block
from paracosm.game.pacing import come_to
from paracosm.game.places import (
    found_places,
    mark_place,
    open_map,
    place_index,
    place_now,
    same_place,
)
from paracosm.game.planner import describe_world, partial_spine
from paracosm.game.spine import CELLS, Spine, SpineError, SpinePlace, check_spine
from paracosm.game.worlds import new_campaign_state
from paracosm.paths import PROMPTS_DIR


def test_a_scenes_place_is_known_by_its_name_however_the_narrator_wrote_it() -> None:
    """A narrator is told to head a scene in one of the plan's places with its name, and
    mostly does. It also writes "The lamp room, by the great lens"."""
    places = demo_spine().places
    assert [place.name for place in places] == [
        "The lighthouse stair", "The lamp room", "The keeper's quarters", "The oil store",
        "The cliff path", "The cove",
    ]  # fmt: skip
    for said, index in (
        ("The lamp room", 1),
        ("the lamp room.", 1),
        ("Lamp Room", 1),
        ("The lamp room, by the great lens", 1),
        ("The foot of the lighthouse stair", 0),  # the opening's own words for it
        ("In the keeper’s quarters", 2),  # a curled apostrophe is the same mark
        ("The oil store door", 3),
        ("The cliff path above the cove", 4),  # it holds two names: the longer is meant
        ("The cove", 5),
        ("A cove", 5),
        # One short word is not enough to know a place by, unless it is the whole of it.
        ("The cove at low tide", None),
        ("The lamp", None),  # part of a name is not the name
        ("The lamproom", None),
        ("The harbour", None),
        ("", None),
    ):
        assert place_index(said, places) == index, said
    assert same_place("The lamp room", "the lamp room.") and not same_place("Lamp", "Lamp room")
    # Where a location holds two of the names, the longer is the one meant, whichever
    # the plan lists first.
    for towers in (("The tower", "The bell tower"), ("The bell tower", "The tower")):
        listed = [SpinePlace(name, "a tower", "top") for name in towers]
        assert listed[place_index("Under the bell tower", listed) or 0].name == "The bell tower"
        assert listed[place_index("The tower stair", listed) or 0].name == "The tower"


def test_a_storys_map_begins_where_it_opens_and_is_lit_as_places_are_reached() -> None:
    spine = demo_spine()
    state = new_campaign_state(demo_world(), spine, player_id="pl_test")
    # It opens in the first of the plan's places, under whatever words its opening has.
    assert state.scene.location == "The foot of the lighthouse stair"
    assert (place_now(state, spine), found_places(state, spine)) == (0, [0])

    state.scene.location = "The lamp room"
    mark_place(state, spine)
    assert (place_now(state, spine), found_places(state, spine)) == (1, [0, 1])
    # Somewhere that is none of them is nowhere on the map, and what was found stays found.
    state.scene.location = "Out on the reef, in the dark"
    mark_place(state, spine)
    assert (place_now(state, spine), found_places(state, spine)) == (None, [0, 1])
    state.scene.location = "The cove"
    mark_place(state, spine)
    assert (place_now(state, spine), found_places(state, spine)) == (5, [0, 1, 5])
    state.scene.location = "The lighthouse stair"
    mark_place(state, spine)
    assert (place_now(state, spine), found_places(state, spine)) == (0, [0, 1, 5])
    # It is begun once: asked again, nothing found is lost and the story is where it was.
    state.scene.location = "The cove"
    mark_place(state, spine)
    open_map(state, spine)
    assert (place_now(state, spine), found_places(state, spine)) == (5, [0, 1, 5])


def test_a_scene_says_it_has_come_somewhere_only_when_the_story_has_moved() -> None:
    """A story opens under its opening's own words for the place, and the narrator then
    heads its scenes with the plan's name for it. Played for real, three stories in six
    told the player over their second scene that they had come to where they stood."""
    spine = demo_spine()
    state = new_campaign_state(demo_world(), spine, player_id="pl_test")
    assert state.places == ["The foot of the lighthouse stair"]
    # The plan's name for the place the story opened in: nobody has moved.
    assert come_to(state, spine, "The lighthouse stair") == ""
    assert state.scene.location == "The lighthouse stair"
    assert state.places == ["The lighthouse stair"] and place_now(state, spine) == 0
    assert come_to(state, spine, "") == "" and state.scene.location == "The lighthouse stair"
    # Somewhere else is said, once, and found on the map.
    assert come_to(state, spine, "The lamp room") == "The lamp room"
    assert (place_now(state, spine), found_places(state, spine)) == (1, [0, 1])
    assert come_to(state, spine, "The lamp room") == ""
    assert come_to(state, spine, "The lamp room, by the great lens") == ""  # the same room
    assert state.places == ["The lighthouse stair", "The lamp room, by the great lens"]
    # Off the map and back: both are moves.
    assert come_to(state, spine, "Out on the reef") == "Out on the reef"
    assert place_now(state, spine) is None
    assert come_to(state, spine, "The lighthouse stair") == "The lighthouse stair"
    assert (place_now(state, spine), found_places(state, spine)) == (0, [0, 1])
    # A story with no places in its plan is told as it always was.
    bare = demo_spine()
    bare.places = []
    plain = new_campaign_state(demo_world(), bare, player_id="pl_test")
    assert come_to(plain, bare, "The lighthouse stair") == "The lighthouse stair"
    assert come_to(plain, None, "The lamp room") == "The lamp room"
    assert plain.places == [
        "The foot of the lighthouse stair", "The lighthouse stair", "The lamp room",
    ]  # fmt: skip


def test_a_story_whose_plan_has_no_places_has_no_map() -> None:
    """A story begun before plans had places keeps the plan it began with."""
    spine = demo_spine()
    spine.places = []
    state = new_campaign_state(demo_world(), spine, player_id="pl_test")
    state.scene.location = "The lamp room"
    mark_place(state, spine)
    assert not [key for key in state.notes if key == "here" or key.startswith("at:")]
    assert (place_now(state, spine), found_places(state, spine)) == (None, [])
    assert (place_now(state, None), found_places(state, None)) == (None, [])
    assert "The places of this story" not in campaign_block(state, spine).text


def test_a_plan_that_arrives_late_begins_the_map_from_wherever_the_story_has_got_to() -> None:
    """A world a player describes is played from its opening while its plan is written."""
    world, full = demo_world(), demo_spine()
    still = new_campaign_state(world, partial_spine(world, "short"), player_id="pl_test")
    assert "here" not in still.notes  # no plan yet, so no places
    merge_plan(still, full)
    assert (place_now(still, full), found_places(still, full)) == (0, [0])

    moved = new_campaign_state(world, partial_spine(world, "short"), player_id="pl_test")
    moved.scene.location = "The lamp room"
    moved.places.append("The lamp room")
    merge_plan(moved, full)
    # Where it opened is found, as it would have been; and so is where it is now.
    assert (place_now(moved, full), found_places(moved, full)) == (1, [0, 1])

    lost = new_campaign_state(world, partial_spine(world, "short"), player_id="pl_test")
    lost.scene.location = "Out on the reef, in the dark"
    lost.places.append("Out on the reef, in the dark")
    merge_plan(lost, full)
    assert (place_now(lost, full), found_places(lost, full)) == (None, [0])


def test_the_narrator_and_the_plan_writer_are_told_what_the_map_needs_of_them() -> None:
    spine = demo_spine()
    state = new_campaign_state(demo_world(), spine, player_id="pl_test")
    assert (
        'The places of this story (a scene in one of them gives its name as "location", '
        "written exactly as here; anywhere else is named in your own words): The lighthouse "
        "stair; The lamp room; The keeper's quarters; The oil store; The cliff path; The cove"
    ) in campaign_block(state, spine).text
    rules = (PROMPTS_DIR / "narrator.md").read_text(encoding="utf-8")
    assert (
        'When the scene is in one of the places your notes list for this story, "location" '
        "is that place's name, exactly as the notes write it."
    ) in rules
    asked = (PROMPTS_DIR / "planner.md").read_text(encoding="utf-8")
    assert '"places": four to six places the story goes, for its map.' in asked
    assert ", ".join(CELLS) in asked  # the cells it is told of are the cells there are
    assert list(CELLS)[:5] == ["top left", "top", "top right", "left", "middle"]
    assert "Where it opens: The foot of the lighthouse stair" in describe_world(demo_world())


def with_places(*places: SpinePlace) -> Spine:
    spine = demo_spine()
    spine.places = list(places)
    return spine


def test_a_map_has_three_to_six_places_each_with_a_name_and_a_cell_of_its_own() -> None:
    check_spine(demo_spine())
    yard, mill, ford = (
        SpinePlace("The yard", "a yard", "top"),
        SpinePlace("The mill", "a mill", "left"),
        SpinePlace("The ford", "a ford", "right"),
    )
    check_spine(with_places(yard, mill, ford))
    for bad, why in (
        ((yard, mill), "3 to 6 places"),
        ((yard, mill, ford, *demo_spine().places[:4]), "3 to 6 places"),
        ((yard, mill, SpinePlace("The ford", "a ford", "top")), "a cell of its own"),
        ((yard, mill, SpinePlace("The ford", "a ford", "centre")), "a cell of its own"),
        ((yard, mill, SpinePlace("the  YARD", "a yard", "right")), "a name of its own"),
        ((yard, mill, SpinePlace("", "a ford", "right")), "a name of its own"),
    ):
        with pytest.raises(SpineError, match=why):
            check_spine(with_places(*bad))
