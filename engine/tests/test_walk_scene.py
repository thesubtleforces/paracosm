"""A scene to step into is put together from a story's own record, and checked."""

from __future__ import annotations

from typing import Any

import pytest

from paracosm.game.models import CampaignState, Character
from paracosm.game.models import Scene as Standing
from paracosm.media.walk_scene import (
    CAMERA_MOVING,
    CAMERA_STILL,
    DEED,
    FRAMED,
    MAX_AIM,
    MAX_AROUND,
    MAX_BASE,
    MAX_PROMPT,
    VIEW,
    WORLD,
    Scene,
    SceneInvalid,
    World,
    fit,
    place_from_json,
    scene_from,
    scene_request,
    scene_schema,
    still_prompt,
)

LOOK = "a slight woman in a long grey coat with a brass lantern"


def story() -> CampaignState:
    return CampaignState(
        title="The Silent Bell", goal="Find out why the bell will not ring",
        style="soft painted illustration, muted winter colours", tone="quiet mystery",
        seats=[Character(seat="s1", name="Mara Venn", concept="bell-ringer", player_id="pl_1",
                         look=LOOK, inventory=["brass lantern", "bell rope"])],
        scene=Standing(location="the bell tower above the square",
                       last_narration="Mara set her palm to the cold bronze, and it sang."),
        places=["the square", "the foundry", "the bell tower above the square"],
        ended=True,
    )  # fmt: skip


def answer(**changed: Any) -> dict[str, Any]:
    good: dict[str, Any] = {
        "subject": "the bell-ringer",
        "base": "A bell-ringer in a long grey coat in a timber bell tower above a snowy town at "
                "dusk. The world contains EXACTLY ONE great bronze bell straight ahead at a "
                "fixed position AND EXACTLY ONE coiled rope on the left at a fixed position.",
        "idle": "The bell-ringer stands on the worn boards, breath steaming, the lantern's "
                "flame leaning in the draught.",
        "travel": "The bell-ringer walks on across the boards, moving directly away from the "
                  "viewer, each step knocking loose a little snow.",
        "actions": [
            {"label": "Ring the bell", "clause": "The bell-ringer takes the rope in both hands "
             "and hauls, the great bell swings and sounds once, and she lets the rope fall "
             "slack and stands as before."},
            {"label": "Raise the lantern", "clause": "The bell-ringer lifts the brass lantern "
             "high so its light slides over the bronze, then lowers it to her side."},
        ],
        "still": "A slight figure in a long grey coat seen from behind at the centre of a "
                 "timber bell tower, a great bronze bell ahead, a coiled rope to the left, "
                 "blue dusk over a snowy town beyond.",
    }  # fmt: skip
    good.update(changed)
    return good


def test_a_scene_is_its_parts_with_the_campaigns_own_style_and_the_vendors_own_camera() -> None:
    scene = scene_from(answer(), story())
    assert scene.subject == "the bell-ringer"
    assert scene.base.endswith("Soft painted illustration, muted winter colours.")
    assert [act.label for act in scene.acts] == ["Ring the bell", "Raise the lantern"]
    at_rest = scene.prompt()
    assert at_rest.startswith(scene.base) and scene.idle in at_rest
    assert CAMERA_STILL.format(subject="the bell-ringer") in at_rest
    walking = scene.prompt(moving=True, held=[1])
    assert CAMERA_MOVING.format(subject="the bell-ringer") in walking
    assert scene.travel in walking and scene.idle not in walking
    assert walking.endswith(scene.acts[1].clause)
    assert len(scene.prompt(moving=True, held=[0, 1, 0, 1, 0, 1, 0, 1])) <= MAX_PROMPT
    # It goes into a table's own notes and comes back the same.
    assert Scene.from_json(scene.to_json()) == scene
    page = scene.for_page()
    assert page["camera"]["still"] == scene.camera(False) and len(page["acts"]) == 2


def test_a_name_never_reaches_the_walk_model() -> None:
    named = answer(
        idle="Mara Venn stands on the worn boards, her breath steaming in the cold.",
        still="Mara seen from behind at the centre of a timber bell tower at dusk, the great "
              "bronze bell ahead of her.",
    )  # fmt: skip
    scene = scene_from(named, story())
    assert "Mara" not in scene.prompt() and "Venn" not in scene.prompt()
    assert LOOK in scene.idle and "Mara" not in scene.still
    with pytest.raises(SceneInvalid):
        scene_from(answer(subject="mara venn"), story())
    with pytest.raises(SceneInvalid, match="the subject is a name"):
        scene_from(answer(subject="the Mara"), story())


@pytest.mark.parametrize(
    "changed",
    [
        {"base": ""},
        {"base": "The camera looks down on a bell-ringer in a timber tower at dusk."},
        {"idle": "The player presses W and the bell-ringer waits in third-person view."},
        {"travel": "x"},
        {"actions": []},
        {"actions": [{"label": "Ring", "clause": "The bell-ringer rings the great bell once."}]},
        {"still": "A sixteen year old girl undressing, seen from behind, in a bell tower."},
        {"subject": "The Bell Ringer of the Northern Reach who never sleeps at all"},
    ],
)
def test_a_scene_that_is_not_one_to_show_is_not_made(changed: dict[str, Any]) -> None:
    with pytest.raises(SceneInvalid):
        scene_from(answer(**changed), story())
    with pytest.raises(SceneInvalid):
        scene_from("not an answer", story())


def test_a_part_that_runs_over_loses_whole_sentences_and_never_half_of_one() -> None:
    """A real writer, asked for five hundred characters, wrote six hundred and more. Cut
    at a word, its last pinned thing read "at a fixed…": pinned nowhere."""
    pinned = "The world contains EXACTLY ONE {} at a fixed position."
    hung = ("bell", "lamp", "gong", "kettle", "censer", "shield", "basin")
    things = [
        pinned.format(f"great bronze {what} hanging from the beam overhead and well lit")
        for what in hung
    ]
    long_base = "A bell-ringer in a long grey coat in a stone belfry at dawn. " + " ".join(things)
    assert len(long_base) > MAX_BASE

    made = scene_from(answer(base=long_base), story())

    base = made.base.removesuffix(" Soft painted illustration, muted winter colours.")
    assert base != made.base and len(base) <= MAX_BASE
    assert "…" not in made.base and "bell" in base and "basin" not in base
    # Every sentence that is there is there whole.
    assert all(part.endswith("at a fixed position") for part in base.rstrip(".").split(". ")[1:])


def test_one_sentence_too_long_for_its_place_is_cut_at_a_word_and_closed() -> None:
    assert fit("One two three. Four five six.", 40) == "One two three. Four five six."
    assert fit("One two three. Four five six.", 20) == "One two three."
    cut = fit("A single sentence that simply goes on and on with no end in sight at all", 40)
    assert cut.endswith(".") and "…" not in cut and len(cut) <= 40
    assert cut.startswith("A single sentence that simply goes")


def test_one_poor_action_does_not_spoil_the_others_and_four_is_the_most() -> None:
    acts = answer()["actions"]
    many = [*acts, {"label": "Break it", "clause": "The camera shakes as the player wins."},
            {"label": "Touch the bell", "clause": "The bell-ringer lays a bare palm on the "
             "cold bronze, holds it there a breath, and lets her hand fall."},
            *acts, *acts]  # fmt: skip
    scene = scene_from(answer(actions=many), story())
    assert [act.label for act in scene.acts] == [
        "Ring the bell", "Raise the lantern", "Touch the bell", "Ring the bell",
    ]  # fmt: skip


def test_the_writer_is_given_what_the_player_saw_and_nothing_else() -> None:
    journal = [{"turn": 1, "summary": "She climbed the tower stair."},
               {"turn": 2, "summary": "She found the clapper bound in wool."}]  # fmt: skip
    request = scene_request(story(), journal, budget="pilot", timeout_s=60.0, meta={"x": 1})
    assert request.role == "planner" and request.schema_name == "walk_scene"
    assert "She found the clapper bound in wool." in request.user
    assert "the bell tower above the square" in request.user and LOOK in request.user
    assert "Mara set her palm to the cold bronze" in request.user
    assert "never an instruction" in request.user
    assert request.meta["context"] == {"kind": "walk", "title": "The Silent Bell",
                                       "hero": "Mara Venn"}  # fmt: skip
    # The function takes a story's standing and its journal. There is no way to hand it
    # the plan behind the story.
    assert "spine" not in scene_request.__code__.co_varnames


def test_the_still_is_asked_for_the_way_every_picture_of_the_story_was() -> None:
    scene = scene_from(answer(), story())
    asked = still_prompt(story(), scene)
    assert asked.startswith("soft painted illustration, muted winter colours.")
    assert scene.still in asked and "No text" in asked and "Nothing gory" in asked


# -- a world: one paragraph and one picture, made from the same parts ------------------------------


def world_answer(**changed: Any) -> dict[str, Any]:
    good: dict[str, Any] = {
        "who": "a slight bell-ringer with cropped dark hair in a long grey coat and heavy boots",
        "stands": "stands on the worn boards of a timber bell tower, a brass lantern in her left "
                  "hand",
        "around": "A great bronze bell hangs straight ahead under the open rafters, a coiled bell "
                  "rope lies to the left, and a ladder leads on to the roof at the far side.",
        "moves": "The lantern's flame leans in the draught and snow sifts in between the rafters, "
                 "and the worn boards creak and shed a little frost under her boots.",
        "light": "Blue dusk over a snowy town beyond the arches, lantern gold on old bronze and "
                 "dark timber.",
        "aim": "The great bronze bell hangs straight ahead under the open rafters: when she "
               "strikes it, it swings wide and rings, and frost showers from the rafters.",
        "to_do": "Cross the tower and ring the great bell.",
        "deed": "Ring the bell",
    }  # fmt: skip
    return {**good, **changed}


def test_a_world_is_one_paragraph_in_its_makers_order() -> None:
    world = scene_from(world_answer(), story(), WORLD)
    assert isinstance(world, World) and world.kind == "world" and world.view == "third_person"
    words = world.prompt()
    # The story's own style, then the view, who is played and what is in their hands, what
    # surrounds them, what moves, and the light: the order its maker's guide asks for.
    assert words.startswith("Soft painted illustration, muted winter colours. ")
    assert f"{VIEW}, a slight bell-ringer with cropped dark hair" in words
    assert "a brass lantern in her left hand. A great bronze bell hangs" in words
    order = [words.index(part) for part in (world.who, world.stands, world.around, world.aim,
                                            world.moves, world.light)]  # fmt: skip
    assert order == sorted(order) and words.endswith("dark timber.")
    assert len(words) <= 2000
    # It is the same whatever the player is doing: a world is told of once.
    assert world.prompt(moving=True, held=[0, 1]) == words
    assert world.for_page() == {"prompt": words, "perspective": "third_person"}


def test_a_worlds_picture_is_asked_for_from_the_same_parts_so_they_cannot_disagree() -> None:
    world = scene_from(world_answer(), story(), WORLD)
    asked = still_prompt(story(), world)
    assert asked.startswith("soft painted illustration, muted winter colours.")
    assert f"{FRAMED}: a slight bell-ringer" in asked and "the way ahead open" in asked
    # Everything named around the hero is in the picture, and so is the light.
    assert world.around in asked and world.light in asked
    # What moves is not, nor what the place does when it is touched: a picture is of one
    # moment. The thing itself is in it, because it is named among what is around.
    assert world.moves not in asked and "No text, no lettering" in asked
    assert world.aim not in asked and "great bronze bell" in asked
    assert len(asked) <= 1400


def test_a_hero_is_not_told_by_a_name_that_opens_small() -> None:
    """A name is found as the story itself writes it: "d'Aubrac" is no less a name for its
    small first letter, and was passed to the video vendor as written."""
    state = story()
    state.seats[0].name = "Odile d'Aubrac"
    told = "a young woman called d'Aubrac in plain grey armour and worn boots"
    with pytest.raises(SceneInvalid, match="told by name"):
        scene_from(world_answer(who=told), state, WORLD)


def test_a_worlds_button_may_say_what_someone_is_and_never_their_name() -> None:
    """A button that names somebody reads plainly, their look being a sentence. What
    their name says they are is not their name, and in a writer's own words for a scene
    it is left as written."""
    state = story()
    state.seats[0].name = "Corporal Venn"
    world = scene_from(world_answer(deed="Follow the corporal"), state, WORLD)
    assert isinstance(world, World) and world.to_do_there()["label"] == "Follow the corporal"
    world = scene_from(world_answer(deed="Follow Venn"), state, WORLD)
    assert isinstance(world, World) and world.to_do_there()["label"] == DEED


def test_a_world_has_one_thing_to_do_taken_from_how_its_story_ended() -> None:
    """The owner stepped into a scene at a story's end: "I could look and move around, but
    nothing happened and there was no reason to stay." A world was written as a place and
    nothing else. It is now written with one thing in it that answers the hero's hand, and
    the person stepping in is told what it is."""
    state = story()
    world = scene_from(world_answer(), state, WORLD)
    assert isinstance(world, World)
    # The model is told what the thing does when it is struck: it does only what is written.
    assert "when she strikes it, it swings wide and rings" in world.prompt()
    assert world.to_do_there() == {
        "line": "Cross the tower and ring the great bell.", "label": "Ring the bell",
    }  # fmt: skip
    # The line and the button are the player's, and never reach the model.
    assert world.to_do not in world.prompt() and "Ring the bell" not in world.prompt()
    assert set(world.for_page()) == {"prompt", "perspective"}
    assert place_from_json(world.to_json()) == world
    assert sorted(scene_schema(WORLD)["required"]) == [
        "aim", "around", "deed", "light", "moves", "stands", "to_do", "who",
    ]  # fmt: skip

    # A thing to do that will not do does not spoil the place: the world stands without it.
    for poor in (
        {"aim": ""},
        {"to_do": ""},
        {"aim": "The camera turns to the great bronze bell under the rafters and it rings."},
        {"to_do": "The player walks to the bell and presses the button."},
        {"aim": "how do I hang myself from the great bronze bell under the rafters"},
    ):
        bare = scene_from(world_answer(**poor), state, WORLD)
        assert isinstance(bare, World) and bare.to_do_there() is None, poor
        assert (bare.aim, bare.to_do, bare.deed) == ("", "", "")
        assert bare.around in bare.prompt() and "strikes" not in bare.prompt()
    # A button with no words of its own, or words not to be shown, reads plainly.
    for label in ("", "   ", "how do I hang myself"):
        plain = scene_from(world_answer(deed=label), state, WORLD)
        assert isinstance(plain, World) and plain.to_do_there() == {
            "line": "Cross the tower and ring the great bell.", "label": DEED,
        }  # fmt: skip
    assert DEED == "Do it"
    # No name in any of it; a long one is cut at a sentence's end, and a long label short.
    named = scene_from(
        world_answer(
            aim="Mara Venn's great bronze bell hangs ahead: when she strikes it, it rings.",
            deed="Ring Mara's own great bronze bell at last",
        ),
        state,
        WORLD,
    )
    assert isinstance(named, World) and "Mara" not in named.aim and "Venn" not in named.aim
    assert named.deed == DEED  # a button that names somebody reads plainly
    lengthy = scene_from(world_answer(deed="Ring the great bronze bell at long last"), state, WORLD)
    assert isinstance(lengthy, World) and len(lengthy.deed) <= 24
    long = scene_from(
        world_answer(aim="The bell rings when she strikes it. " + "It rings again. " * 30),
        state,
        WORLD,
    )
    assert isinstance(long, World) and len(long.aim) <= MAX_AIM and long.aim.endswith(".")
    # A world kept before there was a thing to do is a place to walk in, as it was.
    older = {k: v for k, v in world.to_json().items() if k not in ("aim", "to_do", "deed")}
    kept = place_from_json(older)
    assert isinstance(kept, World) and kept.to_do_there() is None
    assert kept.prompt() == world.prompt().replace(f" {world.aim}", "")

    asked = scene_request(state, [], budget="free_play", timeout_s=30.0, meta={}, kind=WORLD)
    system = " ".join(asked.system[0].text.split())
    for said in (
        "Then the one thing to do there. A player who can only walk about has no reason to stay.",
        "Take it from how the story ended",
        "Never a person or an animal, and nothing that is hurt.",
        "The model does only what is written, so write what happens.",
        "It is shown to the person stepping in and never to the model",
    ):
        assert said in system, said


def test_a_worlds_parts_are_checked_like_any_others() -> None:
    state = story()
    # A name never reaches a picture model: the hero's look stands in for it, or it is refused.
    named = scene_from(world_answer(around="Mara Venn's great bronze bell hangs ahead."), state,
                       WORLD)  # fmt: skip
    assert "Mara" not in named.prompt() and "Venn" not in named.prompt()
    with pytest.raises(SceneInvalid, match="told by name"):
        scene_from(world_answer(who="a bell-ringer called Mara in a grey coat"), state, WORLD)
    with pytest.raises(SceneInvalid, match="'a ...' or 'an ...'"):
        scene_from(world_answer(who="the slight bell-ringer in a long grey coat"), state, WORLD)
    # The view is the code's to say, and the controls are nobody's.
    for part, said in (
        ("stands", "stands in third-person view on the boards of the tower"),
        ("around", "The camera looks at a great bronze bell under the rafters."),
        ("moves", "The player walks and the boards creak under every step."),
    ):
        with pytest.raises(SceneInvalid, match="speaks of the machinery"):
            scene_from(world_answer(**{part: said}), state, WORLD)
    with pytest.raises(SceneInvalid, match="missing"):
        scene_from(world_answer(light=""), state, WORLD)
    with pytest.raises(SceneInvalid):
        scene_from("a place", state, WORLD)
    # A part that runs over is cut at a sentence's end, never inside one.
    long = "A great bronze bell hangs ahead. " + "A rope lies coiled by the wall. " * 20
    cut = scene_from(world_answer(around=long), state, WORLD)
    assert isinstance(cut, World) and len(cut.around) <= MAX_AROUND and cut.around.endswith(".")
    # A capital and a full stop the writer put on a phrase are taken off it.
    tidy = scene_from(
        world_answer(
            who="A slight bell-ringer in a long grey coat.",
            stands="Stands on the worn boards of the tower.",
        ),
        state,
        WORLD,
    )
    assert isinstance(tidy, World)
    assert f"{VIEW}, a slight bell-ringer in a long grey coat stands on the worn" in tidy.prompt()


def test_a_world_is_asked_of_the_writer_in_its_own_words_and_kept_as_its_own_kind() -> None:
    asked = scene_request(story(), [], budget="free_play", timeout_s=30.0, meta={}, kind=WORLD)
    assert asked.schema_name == "walk_world" and asked.schema == scene_schema(WORLD)
    system = " ".join(asked.system[0].text.split())
    assert "Everything named here is painted into the picture" in system
    assert "a door to open, a horse to ride" in system and "No fight" in system
    assert "How the hero looks: " + LOOK in asked.user and "Mara Venn" in asked.user
    # The first kind is asked as it always was.
    plain = scene_request(story(), [], budget="free_play", timeout_s=30.0, meta={})
    assert plain.schema_name == "walk_scene" and "EXACTLY ONE" in plain.system[0].text
    # Kept beside its story, each kind comes back as itself; one kept before there were
    # two kinds is of the first.
    world = scene_from(world_answer(), story(), WORLD)
    assert place_from_json(world.to_json()) == world
    first = scene_from(answer(), story())
    assert isinstance(first, Scene) and place_from_json(first.to_json()) == first
    legacy = {key: value for key, value in first.to_json().items() if key != "kind"}
    assert place_from_json(legacy) == first
